"""Knowledge routes over a real (scripted) ingestion: status, owner edits, bank, pages, leaks."""

from datetime import UTC, datetime

import pytest

from lecturepilot.study.ingest.service import IngestionService
from lecturepilot.study_api.mock_store import MockRecord, write_mock
from lecturepilot.study_api.paths import StudyPaths

from ingest_course import (
    FILES,
    REFERENCE_MARK,
    SEALED_EXAM_MARK,
    SEALED_SOLUTION_MARK,
    fake_model,
    write_course,
)
from study_api_support import use_models

MARKS = (SEALED_EXAM_MARK, SEALED_SOLUTION_MARK, REFERENCE_MARK)


def build(client, files=FILES):
    course_id = client.post("/courses", json={"title": "Signals", "language": "en"}).json()["id"]
    layout = client.app.state.layout
    write_course(layout, course_id, files)
    model = fake_model()
    service = IngestionService(layout, lambda: model, app=client.app)
    client.app.state.ingestion = service
    use_models(client)
    started = client.post(f"/courses/{course_id}/knowledge/ingest")
    assert started.status_code == 202 and started.json()["state"] == "running"
    client.portal.call(service.wait, course_id)
    return course_id


@pytest.fixture
def built(client, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    return client, build(client)


def k(course_id: str, tail: str) -> str:
    return f"/courses/{course_id}/knowledge/{tail}"


def no_private(text: str) -> None:
    assert not any(mark in text for mark in MARKS), text[:400]


def test_status_reports_files_counts_and_seal(built):
    client, course_id = built
    response = client.get(k(course_id, "status"))
    no_private(response.text)
    status = response.json()
    assert status["state"] in ("done", "partial") and not status["seal_decision_pending"]
    files = {f["path"]: f for f in status["files"]}
    assert (
        files["exams/exam-2023.pdf"]["sealed"] and files["exams/exam-2023-solution.pdf"]["sealed"]
    )
    assert files["sheets/sheet1.pdf"]["role"] == "exercise_sheet"
    assert status["counts"]["concepts"] >= 1 and status["counts"]["items_hidden"] >= 1
    assert all({"name", "state", "done"} <= set(s) for s in status["steps"])


def test_single_past_exam_needs_a_seal_decision(client, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    files = {p: v for p, v in FILES.items() if "2022" not in p}
    course_id = build(client, files)
    status = client.get(k(course_id, "status")).json()
    assert status["seal_decision_pending"]
    exam = next(f for f in status["files"] if f["path"] == "exams/exam-2023.pdf")
    assert exam["seal_decision_pending"]
    assert client.post(k(course_id, "ingest")).status_code == 409
    sealed = client.patch(k(course_id, "materials/exams/exam-2023.pdf"), json={"sealed": True})
    assert sealed.status_code == 200 and sealed.json()["sealed"]
    assert not client.get(k(course_id, "status")).json()["seal_decision_pending"]


def test_material_patch_takes_exactly_one_field(built):
    client, course_id = built
    url = k(course_id, "materials/sheets/sheet1.pdf")
    assert client.patch(url, json={}).status_code == 422
    assert client.patch(url, json={"role": "notes", "sealed": True}).status_code == 422
    assert (
        client.patch(k(course_id, "materials/nope.pdf"), json={"role": "notes"}).status_code == 404
    )
    changed = client.patch(url, json={"role": "notes"}).json()
    assert changed["role"] == "notes" and changed["role_source"] == "owner"
    assert client.get(k(course_id, "status")).json()["stale"]


def test_unsealing_is_refused_while_the_sealed_mock_is_open(built):
    client, course_id = built
    paths = StudyPaths(client.app.state.layout, "local-owner", course_id)
    mock = MockRecord(
        mock_id="m" + "1" * 12,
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
    url = k(course_id, "materials/exams/exam-2023.pdf")
    refused = client.patch(url, json={"sealed": False})
    assert refused.status_code == 409 and refused.json()["mock_id"] == mock.mock_id
    write_mock(paths, mock.model_copy(update={"finished_at": datetime.now(UTC)}))
    assert client.patch(url, json={"sealed": False}).json()["sealed"] is False


def test_concepts_edit_and_merge(built):
    client, course_id = built
    view = client.get(k(course_id, "concepts")).json()
    concepts = {c["title"]: c for c in view["concepts"]}
    assert abs(sum(c["exam_weight"] for c in view["concepts"]) - 1) < 1e-6
    assert all(c["evidence_state"] == "untested" for c in view["concepts"])
    ft, conv = concepts["Fourier transform"], concepts["Convolution theorem"]
    renamed = client.patch(k(course_id, f"concepts/{ft['id']}"), json={"title": "FT"}).json()
    assert renamed["title"] == "FT" and renamed["id"] == ft["id"]
    both = {"title": "x", "not_examined": True}
    assert client.patch(k(course_id, f"concepts/{ft['id']}"), json=both).status_code == 422
    off = client.patch(k(course_id, f"concepts/{conv['id']}"), json={"not_examined": True})
    assert off.json()["owner_flags"]["not_examined"] and off.json()["exam_weight"] == 0
    merged = client.post(
        k(course_id, "concepts/merge"), json={"into": ft["id"], "from": [conv["id"]]}
    )
    assert merged.status_code == 200 and merged.json()["id"] == ft["id"]
    assert [c["id"] for c in client.get(k(course_id, "concepts")).json()["concepts"]] == [ft["id"]]
    missing = client.post(k(course_id, "concepts/merge"), json={"into": ft["id"], "from": ["zz"]})
    assert missing.status_code == 404


def test_item_bank_hides_sealed_items_and_private_anchors(built):
    client, course_id = built
    response = client.get(k(course_id, "items"))
    no_private(response.text)
    items = response.json()["items"]
    assert items and all(row["status"] == "active" for row in items)
    status = client.get(k(course_id, "status")).json()
    hidden = {f["path"] for f in status["files"] if f["sealed"] or "solution" in f["role"]}
    for row in items:
        assert all(a["path"] not in hidden for a in row["item"]["anchors"])
    item_id = items[0]["item"]["id"]
    flagged = client.post(k(course_id, f"items/{item_id}/flag"), json={"reason": "wrong stem"})
    assert flagged.status_code == 204
    rows = {r["item"]["id"]: r for r in client.get(k(course_id, "items")).json()["items"]}
    assert rows[item_id]["status"] == "flagged"


def test_pages_and_search_cover_open_material_only(built):
    client, course_id = built
    files = {f["path"]: f for f in client.get(k(course_id, "status")).json()["files"]}
    search = client.get(k(course_id, "search"), params={"q": "Fourier transform"})
    assert search.status_code == 200 and search.json()["hits"]
    no_private(search.text)
    assert all(not files[h["path"]]["sealed"] for h in search.json()["hits"])
    assert client.get(k(course_id, "search"), params={"q": SEALED_EXAM_MARK}).json()["hits"] == []
    hit = search.json()["hits"][0]
    page = client.get(k(course_id, f"pages/{hit['material_digest']}/{hit['page']}"))
    assert page.status_code == 200 and "Fourier" in page.json()["text"]
    sealed_digest = _digest(client, course_id, "exams/exam-2023.pdf")
    assert client.get(k(course_id, f"pages/{sealed_digest}/1")).status_code == 404
    solution = _digest(client, course_id, "sheets/sheet1-solution.pdf")
    assert client.get(k(course_id, f"pages/{solution}/1")).status_code == 404


def _digest(client, course_id: str, path: str) -> str:
    from lecturepilot.study.ingest.paths import KnowledgePaths
    from lecturepilot.study.ingest.snapshot_store import read_materials

    materials = read_materials(KnowledgePaths(client.app.state.layout, course_id))
    return next(m.digest for m in materials.materials if m.path == path)
