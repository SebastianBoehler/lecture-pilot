"""Committed answers are checked against their digest, photos are bounded and frozen per grade
job, and planted links never redirect reads (I05, I06, I07)."""

import json
import os

import pytest

from lecturepilot.study_api import grade_jobs
from lecturepilot.study_api.answers import image_upload
from lecturepilot.study_api.attempt_meta import GradeJob, read_meta, update_meta
from lecturepilot.study_api.paths import StudyPaths
from lecturepilot.study_api.store import StudyStore

from study_api_support import PNG, FakeStructured, grade_all, seed, use_models, wait_grades


@pytest.fixture
def study(client):
    course_id = seed(client)
    fake = FakeStructured({"study.grade": grade_all(met=False)})
    use_models(client, fake)
    return client, course_id, fake


def attempts(course_id: str, tail: str = "") -> str:
    return f"/courses/{course_id}/study/attempts" + (f"/{tail}" if tail else "")


def paths(client, course_id: str) -> StudyPaths:
    return StudyPaths(client.app.state.layout, "local-owner", course_id)


def committed(client, course_id: str, item_id: str = "fr-one", **data) -> str:
    attempt_id = client.post(attempts(course_id), json={"item_id": item_id}).json()["attempt_id"]
    body = {"idempotency_key": "k1", "markdown": "my derivation", **data}
    response = client.post(attempts(course_id, f"{attempt_id}/answer"), data=body)
    assert response.status_code == 200, response.text
    return attempt_id


@pytest.mark.parametrize("damage", ["missing", "changed"])
def test_a_damaged_answer_is_never_shown_or_graded(study, damage):
    client, course_id, fake = study
    attempt_id = committed(client, course_id)
    target = paths(client, course_id).answer_dir(attempt_id) / "answer.json"
    if damage == "missing":
        target.unlink()
    else:
        target.write_text(json.dumps({"markdown": "something else"}), encoding="utf-8")
    shown = client.get(attempts(course_id, attempt_id))
    assert shown.status_code == 500 and shown.json()["detail"]["code"] == "answer_damaged"
    client.post(attempts(course_id, f"{attempt_id}/confidence"), json={"confidence": 3})
    revealed = client.post(attempts(course_id, f"{attempt_id}/reveal"))
    assert revealed.status_code == 500 and revealed.json()["detail"]["code"] == "answer_damaged"
    wait_grades(client)
    assert not [c for c in fake.calls if c.stage == "study.grade"]


def test_images_must_be_complete_files():
    with pytest.raises(Exception) as truncated:
        image_upload(PNG[:-12])
    assert truncated.value.status_code == 415
    with pytest.raises(Exception) as fake_jpeg:
        image_upload(b"\xff\xd8\xff\xe0 no end marker")
    assert fake_jpeg.value.status_code == 415
    assert image_upload(PNG).name.endswith(".png")


def finished_and_marked(client, course_id):
    url = f"/courses/{course_id}/study/mocks"
    mock = client.post(url, json={"delivery": "paper", "timed": False}).json()
    client.post(f"{url}/{mock['mock_id']}/finish")
    base = f"{url}/{mock['mock_id']}/items/fr-one"
    client.post(f"{base}/self-grade", json={"criteria_met": ["k1"]})
    return base, mock["attempts"]["fr-one"]


def png(n: int) -> bytes:  # distinct complete PNGs
    return PNG[:-12] + b"\x00\x00\x00\x01tEXt" + bytes([n]) + b"\x00\x00\x00\x00" + PNG[-12:]


def test_photos_are_bounded_across_requests_and_frozen_while_grading(study, monkeypatch):
    client, course_id, _ = study
    base, attempt_id = finished_and_marked(client, course_id)
    jobs = client.app.state.study.grades

    async def no_grading(*args, **kwargs):
        return None

    monkeypatch.setattr(jobs, "request", no_grading)
    files = [("images[]", (f"p{n}.png", png(n), "image/png")) for n in range(5)]
    assert client.post(f"{base}/photo", files=files).status_code == 200
    more = [("images[]", (f"q{n}.png", png(10 + n), "image/png")) for n in range(4)]
    too_many = client.post(f"{base}/photo", files=more)
    assert too_many.status_code == 413
    stored = list(paths(client, course_id).answer_dir(attempt_id).glob("*.png"))
    assert len(stored) == 5  # nothing was written for the refused batch

    job = GradeJob(status="pending", requested_at="2026-01-01T00:00:00", job_id="g1")
    update_meta(paths(client, course_id), attempt_id, lambda m: setattr(m, "grade_job", job))
    busy = client.post(f"{base}/photo", files=more[:1])
    assert busy.status_code == 409 and busy.json()["code"] == "grading_in_progress"


def test_a_superseded_job_never_records_its_result(study):
    client, course_id, _ = study
    _, attempt_id = finished_and_marked(client, course_id)
    store = StudyStore(client.app.state.layout, "local-owner", "s")
    job = GradeJob(status="pending", requested_at="2026-01-01T00:00:00", job_id="g-new")
    update_meta(paths(client, course_id), attempt_id, lambda m: setattr(m, "grade_job", job))
    item = store.item(course_id, "fr-one")
    stale = grade_jobs.Pending("g-old", item, None, None, None, ())
    output = {"verdicts": [{"criterion_id": c, "met": True, "quote": None} for c in ("k1", "k2")]}
    output |= {"named_error": None, "error_severity": None, "correction_hint": None}
    grade_jobs.record_result(store, course_id, attempt_id, stale, output | {"uncertain": False})
    assert read_meta(paths(client, course_id), attempt_id).grade_job.job_id == "g-new"
    view = client.get(attempts(course_id, attempt_id)).json()
    assert view["grade"]["status"] == "pending"


def test_linked_answer_files_are_refused(study, tmp_path):
    client, course_id, _ = study
    attempt_id = committed(client, course_id)
    directory = paths(client, course_id).answer_dir(attempt_id)
    outside = tmp_path / "outside.png"
    outside.write_bytes(PNG)
    name = "a" * 64 + ".png"
    os.symlink(outside, directory / name)
    image = client.get(attempts(course_id, f"{attempt_id}/images/{name}"))
    assert image.status_code == 404
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "answer.json").write_text((directory / "answer.json").read_text())
    moved = directory.with_name("moved")
    directory.rename(moved)
    os.symlink(elsewhere, directory)
    shown = client.get(attempts(course_id, attempt_id))
    assert shown.status_code == 500 and shown.json()["detail"]["code"] == "answer_damaged"


def boxed(call):
    ids = call.prompt.partition("Judge exactly: ")[2].split("\n")[0].split(", ")
    region = {"image": 0, "box": [0.1, 0.2, 0.6, 0.4]}
    verdicts = [{"criterion_id": i, "outcome": "met", "quote": None, "region": region} for i in ids]
    return {"verdicts": verdicts, "named_error": None, "error_severity": None,
            "correction_hint": None, "uncertain": False}  # fmt: skip


def test_a_located_image_box_is_recorded_as_a_grade(study):
    client, course_id, fake = study
    fake.handlers["study.grade"] = boxed
    files = [("images[]", ("p.png", png(1), "image/png"))]
    attempt_id = client.post(attempts(course_id), json={"item_id": "fr-one"}).json()["attempt_id"]
    body = {"idempotency_key": "k1", "markdown": ""}
    client.post(attempts(course_id, f"{attempt_id}/answer"), data=body, files=files)
    client.post(attempts(course_id, f"{attempt_id}/confidence"), json={"confidence": 3})
    client.post(attempts(course_id, f"{attempt_id}/reveal"))
    client.post(attempts(course_id, f"{attempt_id}/self-mark"), json={"skip": True})
    wait_grades(client)
    grade = client.get(attempts(course_id, f"{attempt_id}/grade")).json()
    assert grade["status"] == "done", grade
    assert grade["verdicts"][0]["region"] == {"image": 0, "box": [0.1, 0.2, 0.6, 0.4]}


def test_a_grade_that_cannot_be_recorded_fails_once_instead_of_repolling(study):
    client, course_id, fake = study
    _, attempt_id = finished_and_marked(client, course_id)
    wait_grades(client)
    calls = len(fake.calls)
    store = StudyStore(client.app.state.layout, "local-owner", "s")
    job = GradeJob(status="pending", requested_at="2026-01-01T00:00:00", job_id="g-bad")
    update_meta(paths(client, course_id), attempt_id, lambda m: setattr(m, "grade_job", job))
    item = store.item(course_id, "fr-one")
    pending = grade_jobs.Pending("g-bad", item, None, None, None, ())
    region = {"image": 0, "box": (0.6, 0.2, 0.1, 0.4)}  # x0 > x1: the event refuses it
    bad = {"verdicts": [{"criterion_id": "k1", "outcome": "met", "quote": None,
                         "region": region, "basis": "region"}],
           "named_error": None, "error_severity": None, "correction_hint": None,
           "uncertain": False}  # fmt: skip
    grade_jobs.record_result(store, course_id, attempt_id, pending, bad, model="m")
    assert read_meta(paths(client, course_id), attempt_id).grade_job.status == "failed"
    client.get(attempts(course_id, f"{attempt_id}/grade"))
    wait_grades(client)
    assert len(fake.calls) == calls  # a failed record is not retried by polling
