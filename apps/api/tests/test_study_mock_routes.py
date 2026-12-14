"""Browser mocks: exam conditions, set-bound attempts, autosave image refs, submit, expiry."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from lecturepilot.study_api.mock_store import read_mock, write_mock
from lecturepilot.study_api.paths import StudyPaths

from study_api_support import (
    PNG,
    FakeStructured,
    grade_all,
    seed,
    snapshot,
    use_models,
    wait_grades,
)

JPEG = b"\xff\xd8\xff\xe0" + b"\0" * 32 + b"\xff\xd9"


@pytest.fixture
def study(client):
    course_id = seed(client)
    fake = FakeStructured({"study.grade": grade_all(met=True)})
    use_models(client, fake)
    return client, course_id


def mocks(course_id: str, tail: str = "") -> str:
    return f"/courses/{course_id}/study/mocks" + (f"/{tail}" if tail else "")


def attempts(course_id: str, tail: str = "") -> str:
    return f"/courses/{course_id}/study/attempts" + (f"/{tail}" if tail else "")


def test_browser_mock_runs_under_exam_conditions(study):
    client, course_id = study
    created = client.post(mocks(course_id), json={"timed": True, "minutes": 30})
    assert created.status_code == 201, created.text
    assert "SECRET" not in created.text
    mock = created.json()
    assert mock["state"] == "open" and mock["gating"] and mock["exam_conditions_until"]
    assert [i["id"] for i in mock["items"]] == list(mock["attempts"])
    assert all(i["family_id"] is None for i in mock["items"])
    again = client.post(mocks(course_id), json={"timed": True})
    assert again.status_code == 200 and again.json()["mock_id"] == mock["mock_id"]
    listed = client.get(mocks(course_id)).json()
    summary = listed["mocks"][0]
    assert summary["gating"] and summary["mock_id"] == mock["mock_id"] and listed["now"]

    item_id, attempt_id = next(iter(mock["attempts"].items()))
    blocked = client.post(attempts(course_id), json={"item_id": item_id})
    assert blocked.status_code == 409 and blocked.json()["mock_id"] == mock["mock_id"]
    for tail, kwargs in (
        ("answer", {"data": {"idempotency_key": "k", "markdown": "x"}}),
        ("reveal", {}),
        ("help", {"json": {"level": "prompt"}}),
    ):
        response = client.post(attempts(course_id, f"{attempt_id}/{tail}"), **kwargs)
        assert response.status_code == 409 and response.json()["mock_id"] == mock["mock_id"]

    today = client.get("/study/today").json()
    course = next(c for c in today["courses"] if c["course_id"] == course_id)
    resumes = [e for e in course["entries"] if e["kind"] == "resume"]
    assert [e.get("mock_id") for e in resumes] == [mock["mock_id"]]
    assert all(not e["item_ids"] for e in resumes)


def test_autosave_stores_images_once_and_returns_url_refs(study):
    client, course_id = study
    mock = client.post(mocks(course_id), json={"timed": False}).json()
    item_id = next(i["id"] for i in mock["items"] if i["form"] == "free_response")
    url = mocks(course_id, f"{mock['mock_id']}/answers/{item_id}")
    first = client.put(
        url, data={"markdown": "draft"}, files=[("images[]", ("a.png", PNG, "image/png"))]
    )
    assert first.status_code == 200, first.text
    [ref] = first.json()["images"]
    assert ref.startswith(f"/courses/{course_id}/study/mocks/{mock['mock_id']}/images/")
    assert client.get(ref).content == PNG
    second = client.put(
        url,
        data={"markdown": "draft 2", "keep_images": json.dumps([ref])},
        files=[("images[]", ("b.jpg", JPEG, "image/jpeg"))],
    )
    kept, new = second.json()["images"]
    assert kept == ref and new.endswith(".jpg")
    same = client.put(
        url,
        data={"keep_images": json.dumps([ref])},
        files=[
            ("images[]", ("a.png", PNG, "image/png")),
            ("images[]", ("c.png", PNG, "image/png")),
        ],
    )
    assert same.json()["images"] == [ref, ref, ref]  # one ref per file, in order
    client.put(url, data={"markdown": "draft 2", "keep_images": json.dumps([kept, new])})
    bad = client.put(url, data={"keep_images": json.dumps(["/x/" + "0" * 64 + ".png"])})
    assert bad.status_code == 422
    view = client.get(mocks(course_id, mock["mock_id"])).json()
    assert view["answers"][item_id]["images"] == [kept, new]


def test_submit_commits_reveals_and_is_idempotent(study):
    client, course_id = study
    mock = client.post(mocks(course_id), json={"timed": True, "minutes": 30}).json()
    mid = mock["mock_id"]
    answered = next(i for i in mock["items"] if i["form"] == "free_response")
    client.put(mocks(course_id, f"{mid}/answers/{answered['id']}"), data={"markdown": "mine"})
    bad = client.post(mocks(course_id, f"{mid}/submit"), json={"confidence": {"nope": 2}})
    assert bad.status_code == 422
    body = {"confidence": {answered["id"]: 3}}
    submitted = client.post(mocks(course_id, f"{mid}/submit"), json=body)
    assert submitted.status_code == 200, submitted.text
    view = submitted.json()
    assert view["state"] == "submitted" and not view["gating"]
    assert [r["item"]["id"] for r in view["results"]] == [i["id"] for i in view["items"]]
    assert all(r["reveal"] is not None for r in view["results"])
    assert all(r["stage"] in ("revealed", "graded", "correcting", "done") for r in view["results"])
    mine = next(r for r in view["results"] if r["item"]["id"] == answered["id"])
    assert mine["confidence"] == 3 and mine["answer"]["markdown"] == "mine"
    blank = next(r for r in view["results"] if r["item"]["id"] != answered["id"])
    assert blank["answer"]["could_not_start"]
    wait_grades(client)
    again = client.post(mocks(course_id, f"{mid}/submit"), json={})
    assert again.json()["submitted_at"] == view["submitted_at"]
    assert (
        client.put(mocks(course_id, f"{mid}/answers/{answered['id']}"), data={}).status_code == 409
    )
    marked = client.post(
        attempts(course_id, f"{mine['attempt_id']}/self-mark"), json={"skip": True}
    )
    assert marked.json()["grade"]["status"] == "done"
    assert client.post(attempts(course_id), json={"item_id": "fr-two"}).status_code in (200, 201)


def test_expired_browser_mock_is_submitted_by_the_server(study):
    client, course_id = study
    mock = client.post(mocks(course_id), json={"timed": True, "minutes": 10}).json()
    paths = StudyPaths(client.app.state.layout, "local-owner", course_id)
    record = read_mock(paths, mock["mock_id"])
    past = datetime.now(UTC) - timedelta(minutes=30)
    write_mock(paths, record.model_copy(update={"started_at": past, "ends_at": past}))
    summary = client.get(mocks(course_id)).json()["mocks"][0]
    assert summary["state"] == "submitted" and not summary["gating"]
    assert client.post(attempts(course_id), json={"item_id": "fr-two"}).status_code in (200, 201)


def test_solutions_wait_for_submit_in_browser_mocks(study):
    client, course_id = study
    mock = client.post(mocks(course_id), json={"timed": False}).json()
    url = mocks(course_id, f"{mock['mock_id']}/solutions/pdf")
    assert client.get(url, params={"format": "html"}).status_code == 409
    client.post(mocks(course_id, f"{mock['mock_id']}/submit"))
    sheet = client.get(url, params={"format": "html"})
    assert sheet.status_code == 200 and sheet.headers["x-lecturepilot-renderer"] == "html"
    assert "SECRET criterion" in sheet.text and "script" not in sheet.text.lower()
    assert "default-src 'none'" in sheet.headers["content-security-policy"]


def test_open_practice_attempts_are_not_adopted_by_a_mock(study):
    client, course_id = study
    open_attempt = client.post(attempts(course_id), json={"item_id": "fr-one"}).json()
    mock = client.post(mocks(course_id), json={"timed": False, "minutes": 120}).json()
    assert "fr-one" not in mock["attempts"]
    assert open_attempt["attempt_id"] not in mock["attempts"].values()


def test_a_planned_exam_starts_with_the_plans_own_items(study, monkeypatch):
    from datetime import date
    from types import SimpleNamespace

    from lecturepilot.study.plan_models import PlanEntry
    from lecturepilot.study_api import mocks as module
    from lecturepilot.study_api.plan_entries import entry_id

    client, course_id = study
    items = [i for i in snapshot(course_id)[0].items if i.status == "active"][:2]
    planned = PlanEntry(
        course_id=course_id,
        kind="mock",
        mode="mock",
        item_ids=[i.id for i in items],
        concept_ids=sorted({c for i in items for c in i.concept_ids}),
        est_minutes=30,
        hide_method_title=True,
        reason="progress exam",
    )
    today = date(2026, 12, 15)
    plan = SimpleNamespace(today=today, entries=[planned], more=[])
    monkeypatch.setattr(module, "course_plan", lambda *args: plan)
    stale = client.post(mocks(course_id), json={"entry_id": "p0000"})
    assert stale.status_code == 409
    created = client.post(mocks(course_id), json={"entry_id": entry_id(planned, today)})
    assert created.status_code == 201, created.text
    mock = created.json()
    assert list(mock["attempts"]) == [i.id for i in items]
    assert mock["minutes"] == sum(i.est_minutes for i in items) and mock["timed"]
