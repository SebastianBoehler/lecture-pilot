"""Sets survive interrupted writes, paper photos need a self-grade, grading never races (B06,
B07, I02, I03, I12) and damaged mock records keep exam conditions closed."""

import asyncio

import pytest

from lecturepilot.study_api import attempts as lifecycle
from lecturepilot.study_api import mocks as mock_flow
from lecturepilot.study_api.attempt_meta import read_meta, update_meta
from lecturepilot.study_api.mock_store import write_mock
from lecturepilot.study_api.paths import StudyPaths
from lecturepilot.study_api.store import StudyStore

from study_api_support import PNG, FakeStructured, grade_all, seed, use_models, wait_grades


@pytest.fixture
def study(client):
    course_id = seed(client)
    fake = FakeStructured({"study.grade": grade_all(met=True)})
    use_models(client, fake)
    return client, course_id, fake


def mocks(course_id: str, tail: str = "") -> str:
    return f"/courses/{course_id}/study/mocks" + (f"/{tail}" if tail else "")


def paths(client, course_id: str) -> StudyPaths:
    return StudyPaths(client.app.state.layout, "local-owner", course_id)


def finished_paper_mock(client, course_id):
    mock = client.post(mocks(course_id), json={"delivery": "paper", "timed": False}).json()
    client.post(mocks(course_id, f"{mock['mock_id']}/finish"))
    item = next(i for i in mock["items"] if i["form"] == "free_response")
    return mock, item["id"]


def test_paper_photo_and_skip_need_a_self_grade_first(study):
    client, course_id, fake = study
    mock, item_id = finished_paper_mock(client, course_id)
    mid, attempt_id = mock["mock_id"], mock["attempts"][item_id]
    files = [("images[]", ("p.png", PNG, "image/png"))]
    early = client.post(mocks(course_id, f"{mid}/items/{item_id}/photo"), files=files)
    assert early.status_code == 409 and early.json()["code"] == "self_grade_required"
    skip = client.post(
        f"/courses/{course_id}/study/attempts/{attempt_id}/self-mark", json={"skip": True}
    )
    assert skip.status_code == 409 and skip.json()["code"] == "self_grade_required"
    assert not fake.calls
    view = client.get(f"/courses/{course_id}/study/attempts/{attempt_id}").json()
    assert view["grade"] is None or not view["grade"]["verified"]


def test_interrupted_submit_completes_with_the_frozen_answers(study, monkeypatch):
    client, course_id, _ = study
    mock = client.post(mocks(course_id), json={"timed": False}).json()
    mid = mock["mock_id"]
    url = mocks(course_id, f"{mid}/answers/fr-one")
    assert client.put(url, data={"markdown": "first answer"}).status_code == 200

    def failing(paths_, record):
        if record.submitted_at is not None:
            raise OSError("disk full")
        write_mock(paths_, record)

    monkeypatch.setattr(mock_flow, "write_mock", failing)
    with pytest.raises(OSError):
        client.post(mocks(course_id, f"{mid}/submit"))
    monkeypatch.setattr(mock_flow, "write_mock", write_mock)

    changed = client.put(url, data={"markdown": "a different answer"})
    assert changed.status_code == 409
    attempt = client.get(f"/courses/{course_id}/study/attempts/{mock['attempts']['fr-one']}")
    assert attempt.status_code == 200 and attempt.json()["answer"]["markdown"] == "first answer"
    view = client.get(mocks(course_id, mid)).json()
    assert view["state"] == "submitted"
    again = client.post(mocks(course_id, f"{mid}/submit"))
    assert again.status_code == 200 and again.json()["state"] == "submitted"


def test_interrupted_creation_is_completed_on_the_next_read(study, monkeypatch):
    client, course_id, _ = study
    real, calls = lifecycle.issue, []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise OSError("crash while issuing")
        return real(*args, **kwargs)

    monkeypatch.setattr(lifecycle, "issue", flaky)
    with pytest.raises(OSError):
        client.post(mocks(course_id), json={"timed": False})
    monkeypatch.setattr(lifecycle, "issue", real)
    listed = client.get(mocks(course_id)).json()["mocks"]
    assert len(listed) == 1
    view = client.get(mocks(course_id, listed[0]["mock_id"])).json()
    for attempt_id in view["attempts"].values():
        got = client.get(f"/courses/{course_id}/study/attempts/{attempt_id}")
        assert got.status_code == 200, got.text
    again = client.post(mocks(course_id), json={"timed": False})
    assert again.status_code == 200 and again.json()["mock_id"] == view["mock_id"]


def test_autosave_retries_never_restore_an_older_draft(study):
    client, course_id, _ = study
    mock = client.post(mocks(course_id), json={"timed": False}).json()
    url = mocks(course_id, f"{mock['mock_id']}/answers/fr-one")
    client.put(url, data={"markdown": "A", "idempotency_key": "ka"})
    client.put(url, data={"markdown": "B", "idempotency_key": "kb"})
    retried = client.put(url, data={"markdown": "A", "idempotency_key": "ka"})
    assert retried.status_code == 200 and retried.json()["markdown"] == "B"
    mcq = mocks(course_id, f"{mock['mock_id']}/answers/mcq-one")
    assert client.put(mcq, data={"choice": "Z"}).status_code == 422
    order = mocks(course_id, f"{mock['mock_id']}/answers/ord-one")
    assert client.put(order, data={"ordering": '["x"]'}).status_code == 422
    submitted = client.post(mocks(course_id, f"{mock['mock_id']}/submit")).json()
    ids = [i["id"] for i in submitted["items"]]
    ordered = submitted["results"][ids.index("ord-one")]
    assert ordered["answer"]["could_not_start"]


def test_concurrent_grade_requests_make_one_provider_call(study):
    client, course_id, fake = study
    gate = asyncio.Event()
    calls = []

    async def slow(call):
        calls.append(call)
        await gate.wait()
        return await FakeStructured({"study.grade": grade_all(met=True)}).complete(call)

    fake.complete = slow
    mock = client.post(mocks(course_id), json={"timed": False}).json()
    client.put(mocks(course_id, f"{mock['mock_id']}/answers/fr-one"), data={"markdown": "x"})
    jobs = client.app.state.study.grades
    jobs.reconcile = lambda *args, **kwargs: asyncio.sleep(0)  # submit schedules nothing
    client.post(mocks(course_id, f"{mock['mock_id']}/submit"))
    attempt_id = mock["attempts"]["fr-one"]
    store = StudyStore(client.app.state.layout, "local-owner", "s")

    async def race():
        await asyncio.gather(*(jobs.request(store, course_id, attempt_id) for _ in range(3)))
        await jobs.regrade(store, course_id, attempt_id)
        gate.set()

    client.portal.call(race)
    wait_grades(client)
    assert len(calls) == 1


def test_set_reads_reschedule_interrupted_and_missing_grades(study, monkeypatch):
    client, course_id, fake = study
    mock = client.post(mocks(course_id), json={"timed": False}).json()
    client.put(mocks(course_id, f"{mock['mock_id']}/answers/fr-one"), data={"markdown": "x"})
    jobs = client.app.state.study.grades

    async def nothing(*args, **kwargs):
        return None

    monkeypatch.setattr(jobs, "reconcile", nothing)  # the process dies before scheduling
    client.post(mocks(course_id, f"{mock['mock_id']}/submit"))
    monkeypatch.undo()
    use_models(client, fake)  # a fresh process: no live tasks
    attempt_id = mock["attempts"]["fr-one"]
    update_meta(paths(client, course_id), attempt_id, lambda m: setattr(m, "grade_job", None))
    assert not [c for c in fake.calls if c.stage == "study.grade"]
    client.get(mocks(course_id, mock["mock_id"]))
    wait_grades(client)
    assert [c for c in fake.calls if c.stage == "study.grade"]
    assert read_meta(paths(client, course_id), attempt_id).grade_job is None


def test_a_damaged_mock_record_keeps_exam_conditions_closed(study):
    client, course_id, _ = study
    target = paths(client, course_id).mock("mbroken")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text('{"mock_id": "mbroken"}', encoding="utf-8")
    response = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": "fr-one"})
    assert response.status_code == 409 and response.json()["code"] == "set_damaged"


def test_worksheet_photo_grading_is_attributed_to_its_course(client, monkeypatch):
    from lecturepilot.llm.usage_report import current_course
    from lecturepilot.study_api import paper_render

    monkeypatch.setattr(
        paper_render, "compile_pdf", lambda *, source, output: output.write_bytes(b"%PDF")
    )
    course_id = seed(client)
    seen = []

    def handler(call):
        seen.append(current_course.get())
        return grade_all(met=True)(call)

    use_models(client, FakeStructured({"study.grade": handler}))
    sheet = client.post("/study/today/worksheet", json={"course_id": course_id}).json()
    wid = sheet["worksheet_id"]
    client.post(f"/study/worksheets/{wid}/finish", json={})
    item = next(i for i in sheet["items"] if i["form"] == "free_response")
    base = f"/study/worksheets/{wid}/items/{item['id']}"
    client.post(f"{base}/self-grade", json={"criteria_met": ["k1", "k2"]})
    files = [("images[]", ("p.png", PNG, "image/png"))]
    assert client.post(f"{base}/photo", files=files).status_code == 200
    wait_grades(client)
    assert seen == [course_id]


@pytest.mark.parametrize(("minutes", "status"), [(4, 422), (5, 201), (600, 201), (601, 422)])
def test_mock_minutes_are_bounded_5_to_600(study, minutes, status):
    client, course_id, _ = study
    response = client.post(mocks(course_id), json={"timed": True, "minutes": minutes})
    assert response.status_code == status, response.text
