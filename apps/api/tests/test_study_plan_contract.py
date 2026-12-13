"""Plan-facing contract: worked examples (F02), weight units (F03), worksheet listing (F04),
shared plan inputs (F09) and unbuilt courses (F10)."""

from datetime import date, timedelta

import pytest

from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.snapshot_store import write_snapshot
from lecturepilot.study_api import paper_render
from lecturepilot.study_api.paths import StudyPaths

from study_api_support import FakeStructured, seed, snapshot, use_models


@pytest.fixture
def study(client, monkeypatch):
    monkeypatch.setattr(
        paper_render, "compile_pdf", lambda *, source, output: output.write_bytes(b"%PDF")
    )
    exam = (date.today() + timedelta(days=30)).isoformat()
    course_id = seed(client, exam_date=exam)
    use_models(client, FakeStructured())
    return client, course_id


def worked(client, course_id, item_id, **params):
    url = f"/courses/{course_id}/study/worked-examples/{item_id}"
    return client.get(url, params=params)


def test_a_problem_without_a_solution_is_no_worked_example(study):
    client, course_id = study
    knowledge, materials = snapshot(course_id)
    bare = [
        i.model_copy(update={"private": i.private.model_copy(
            update={"worked_solution": None, "reference": ""}
        )}) if i.id == "fr-one" else i
        for i in knowledge.items
    ]  # fmt: skip
    paths = KnowledgePaths(client.app.state.layout, course_id)
    write_snapshot(paths, knowledge.model_copy(update={"items": bare}), materials, {}, {})
    missing = worked(client, course_id, "fr-one")
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "no_worked_example"
    log = StudyPaths(client.app.state.layout, "local-owner", course_id).events
    assert not log.exists() or '"help_opened"' not in log.read_text()


def test_worked_example_accepts_the_request_timezone(study):
    client, course_id = study
    bad = worked(client, course_id, "fr-one", timezone="Mars/Olympus")
    assert bad.status_code == 422
    planned = worked(client, course_id, "fr-one", timezone="Pacific/Kiritimati")
    assert planned.status_code in (200, 409)
    if planned.status_code == 200:
        assert planned.json()["worked_solution_markdown"].strip()


def test_today_weights_are_fractions_and_unbuilt_courses_are_localised(study):
    client, course_id = study
    client.post("/courses", json={"title": "Empty", "language": "de"})
    today = client.get("/study/today", params={"locale": "de"}).json()
    course = next(c for c in today["courses"] if c["course_id"] == course_id)
    assert all(0 <= t["exam_weight"] <= 1 for t in course["uncovered"])
    empty = next(c for c in today["courses"] if not c["ready"])
    assert empty["messages"] == [
        "Lade Material hoch und baue die Wissensbasis auf, um einen Plan zu erhalten."
    ]
    assert "phase" in empty and empty["phase"] is None
    assert "days_remaining" in empty and empty["days_remaining"] is None


def test_uncovered_weight_matches_the_concept_share(study):
    client, course_id = study
    today = client.get("/study/today").json()
    course = next(c for c in today["courses"] if c["course_id"] == course_id)
    concepts = client.get(f"/courses/{course_id}/knowledge/concepts").json()["concepts"]
    share = {c["id"]: c["exam_weight"] for c in concepts}
    assert course["uncovered"], "the seeded plan leaves a topic uncovered"
    for topic in course["uncovered"]:
        assert topic["exam_weight"] == pytest.approx(share[topic["concept_id"]])


def test_finished_worksheets_stay_listed_until_reviewed(study):
    client, course_id = study
    created = client.post("/study/today/worksheet", json={"course_id": course_id})
    assert created.status_code == 201, created.text
    sheet = created.json()
    wid = sheet["worksheet_id"]
    bad = client.post("/study/today/worksheet", json={"timezone": "Mars/Olympus"})
    assert bad.status_code == 422
    client.post(f"/study/worksheets/{wid}/finish", json={})

    def listed(status):
        rows = client.get("/study/worksheets", params={"status": status}).json()["worksheets"]
        return {r["worksheet_id"]: r["status"] for r in rows}

    assert wid not in listed("open")
    assert listed("awaiting_review") == {wid: "awaiting_review"}
    first, *rest = [i["id"] for i in sheet["items"]]
    base = f"/study/worksheets/{wid}/items"
    client.post(f"{base}/{first}/self-grade", json={"criteria_met": ["k1", "k2"]})
    assert listed("awaiting_review") == {wid: "awaiting_review"} or not rest
    for item_id in rest:
        client.post(f"{base}/{item_id}/self-grade", json={"criteria_met": ["k1", "k2"]})
    assert listed("all")[wid] in ("done", "awaiting_review")


def test_worksheet_retry_returns_the_open_sheet_even_when_nothing_is_left(study):
    client, course_id = study
    first = client.post("/study/today/worksheet", json={"course_id": course_id}).json()
    again = client.post("/study/today/worksheet", json={"course_id": course_id})
    assert again.status_code == 200 and again.json()["worksheet_id"] == first["worksheet_id"]
    anywhere = client.post("/study/today/worksheet", json={})
    assert anywhere.status_code == 200
    assert anywhere.json()["worksheet_id"] == first["worksheet_id"]


def test_a_mock_prefers_spare_items_and_reports_the_reserve_it_spends():
    from datetime import UTC, datetime

    from lecturepilot.study.replay import replay
    from lecturepilot.study_api.mock_select import select_mock

    knowledge, _ = snapshot("c")
    at = datetime.now(UTC)
    items, note = select_mock(knowledge, replay([], knowledge, at), 10, ["c-ft"], True, at)
    assert [i.id for i in items][:1] == ["fr-one"]  # a family with a spare fresh item first
    everything, note = select_mock(knowledge, replay([], knowledge, at), 120, None, True, at)
    reserved = {"mcq-one", "num-one", "ord-one"} & {i.id for i in everything}
    assert f"{len(reserved)} last unseen problem(s) of their family" in note
