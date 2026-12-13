"""Sealing and ingestion safety over HTTP: quarantine, role edits, interrupted builds."""

import json
from datetime import UTC, datetime

import pytest

from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import IngestStatus
from lecturepilot.study.ingest.service import IngestionService
from lecturepilot.study.ingest.status_store import write_status
from lecturepilot.study_api.mock_store import MockRecord, write_mock
from lecturepilot.study_api.paths import StudyPaths

from ingest_course import FILES, SEALED_EXAM_MARK, fake_model
from ingest_helpers import add_file
from knowledge_support import build, digest_of, k, no_private

SINGLE = {p: v for p, v in FILES.items() if "2022" not in p}


@pytest.fixture(autouse=True)
def unbounded(monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")


def _exposed(client, course_id: str) -> None:
    for url in ("items", "concepts", "status"):
        no_private(client.get(k(course_id, url)).text)
    for query in (SEALED_EXAM_MARK, "convolution theorem", "Final exam"):
        found = client.get(k(course_id, "search"), params={"q": query})
        no_private(json.dumps(found.json()["hits"]))
    digest = digest_of(client, course_id, "exams/exam-2023.pdf")
    assert client.get(k(course_id, f"pages/{digest}/1")).status_code == 404


def test_a_pending_single_exam_is_quarantined_until_the_owner_decides(client):
    model = fake_model()
    course_id = build(client, SINGLE, model)
    status = client.get(k(course_id, "status")).json()
    exam = next(f for f in status["files"] if f["path"] == "exams/exam-2023.pdf")
    assert status["seal_decision_pending"] and exam["seal_decision_pending"] and exam["sealed"]
    items = client.get(k(course_id, "items")).json()["items"]
    assert not [r for r in items if r["origin"] == "past_exam"]
    _exposed(client, course_id)
    for request in model.requests:  # only isolated sealed calls ever saw the paper
        if not request.step.startswith("sealed-") and request.step != "role":
            assert SEALED_EXAM_MARK not in "\n".join(request.texts()), request.step

    opened = client.patch(k(course_id, "materials/exams/exam-2023.pdf"), json={"sealed": False})
    assert opened.status_code == 200 and not opened.json()["sealed"]
    assert not client.get(k(course_id, "status")).json()["seal_decision_pending"]
    client.post(k(course_id, "ingest"))
    client.portal.call(client.app.state.ingestion.wait, course_id)
    items = client.get(k(course_id, "items")).json()["items"]
    assert [r for r in items if r["origin"] == "past_exam"]


def _open_sealed_mock(client, course_id: str) -> MockRecord:
    paths = StudyPaths(client.app.state.layout, "local-owner", course_id)
    mock = MockRecord(
        mock_id="m" + "2" * 12,
        course_id=course_id,
        kind="sealed",
        delivery="paper",
        timed=False,
        minutes=90,
        created_at=datetime.now(UTC),
        item_ids=[],
        attempts={},
    )
    write_mock(paths, mock)
    return mock


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("exams/exam-2023.pdf", {"role": "notes"}),
        ("exams/exam-2023-solution.pdf", {"pairs_with": None}),
        ("exams/exam-2023-solution.pdf", {"role": "notes"}),
    ],
)
def test_role_edits_cannot_unseal_during_an_open_sealed_mock(client, path, body):
    course_id = build(client)
    mock = _open_sealed_mock(client, course_id)
    before = client.get(k(course_id, "status")).json()
    refused = client.patch(k(course_id, f"materials/{path}"), json=body)
    assert refused.status_code == 409 and refused.json()["mock_id"] == mock.mock_id
    after = client.get(k(course_id, "status")).json()
    assert {f["path"]: f["sealed"] for f in after["files"]} == {
        f["path"]: f["sealed"] for f in before["files"]
    }
    _exposed(client, course_id)
    assert client.patch(k(course_id, "materials/sheets/sheet1.pdf"), json=body).status_code in (
        200,
        422,
    )


def test_unbuilt_files_cannot_be_edited_and_report_null_roles(client):
    course_id = build(client)
    add_file(client.app.state.layout, course_id, "slides/broken.pdf", b"%PDF-1.4 broken")
    client.post(k(course_id, "ingest"))
    client.portal.call(client.app.state.ingestion.wait, course_id)
    files = {f["path"]: f for f in client.get(k(course_id, "status")).json()["files"]}
    broken = files["slides/broken.pdf"]
    assert broken["status"] == "failed"
    url = k(course_id, "materials/slides/broken.pdf")
    refused = client.patch(url, json={"role": "notes"})
    assert refused.status_code == 409 and refused.json()["detail"]
    assert client.patch(k(course_id, "materials/nope.pdf"), json={"role": "notes"}).status_code == (
        404
    )


def test_a_finished_build_has_no_pending_step(client):
    course_id = build(client)
    steps = client.get(k(course_id, "status")).json()["steps"]
    assert any(s["name"].startswith("sealed-") for s in steps)
    assert all(s["state"] in ("done", "failed", "skipped") for s in steps), steps


def test_a_build_without_a_live_job_reports_interrupted_and_can_restart(client):
    course_id = build(client)
    paths = KnowledgePaths(client.app.state.layout, course_id)
    write_status(paths, IngestStatus(course_id=course_id, state="running", job_id="gone"))
    model = fake_model()
    client.app.state.ingestion = IngestionService(
        client.app.state.layout, lambda: model, app=client.app
    )
    assert client.get(k(course_id, "status")).json()["state"] == "interrupted"
    restarted = client.post(k(course_id, "ingest"))
    assert restarted.status_code == 202 and restarted.json()["state"] == "running"
    assert restarted.json()["job_id"] != "gone"
    client.portal.call(client.app.state.ingestion.wait, course_id)
    assert client.get(k(course_id, "status")).json()["state"] in ("done", "partial")


async def test_simultaneous_starts_share_one_job(tmp_path):
    from ingest_course import write_course
    from ingest_helpers import make_course

    import asyncio

    layout, course_id = make_course(tmp_path)
    write_course(layout, course_id)
    model = fake_model()
    service = IngestionService(layout, lambda: model)
    first, second = await asyncio.gather(
        service.start_ingestion(course_id), service.start_ingestion(course_id)
    )
    await service.wait(course_id)
    assert first.job_id == second.job_id
    assert model.steps().count("role") == len(
        {r.prompt for r in model.requests if r.step == "role"}
    )


def test_flagging_an_item_in_an_open_mock_keeps_the_mock_usable(client):
    course_id = build(client)
    mocks = f"/courses/{course_id}/study/mocks"
    mock = client.post(mocks, json={"timed": False}).json()
    item_id, attempt_id = next(iter(mock["attempts"].items()))
    flagged = client.post(k(course_id, f"items/{item_id}/flag"), json={"reason": "typo"})
    assert flagged.status_code == 204
    again = client.get(f"{mocks}/{mock['mock_id']}")
    assert again.status_code == 200 and item_id in [i["id"] for i in again.json()["items"]]
    attempt = client.get(f"/courses/{course_id}/study/attempts/{attempt_id}")
    assert attempt.status_code == 200 and attempt.json()["item"]["id"] == item_id
    submitted = client.post(f"{mocks}/{mock['mock_id']}/submit", json={})
    assert submitted.status_code == 200 and submitted.json()["state"] == "submitted"
