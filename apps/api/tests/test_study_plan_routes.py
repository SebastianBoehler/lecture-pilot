"""Today's plan over HTTP: entry ids, text codes, method hiding, settings and overrides."""

import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from study_api_support import FakeStructured, seed, use_models


@pytest.fixture
def study(client):
    exam = (date.today() + timedelta(days=30)).isoformat()
    course_id = seed(client, exam_date=exam)
    use_models(client, FakeStructured())
    return client, course_id


def course_of(today: dict, course_id: str) -> dict:
    return next(c for c in today["courses"] if c["course_id"] == course_id)


def test_today_lists_entries_with_ids_and_public_text(study):
    client, course_id = study
    client.put("/study/settings", json={"daily_minutes": 60, "timezone": "Europe/Berlin"})
    response = client.get("/study/today", params={"timezone": "Australia/Sydney"})
    assert response.status_code == 200, response.text
    assert "SECRET" not in response.text
    today = response.json()
    assert today["timezone"] == "Europe/Berlin"  # the settings zone is authoritative
    course = course_of(today, course_id)
    assert course["ready"] and course["entries"]
    for entry in course["entries"]:
        assert entry["entry_id"].startswith("p") and entry["text"]["code"]
        if entry["hide_method_title"]:
            assert "reason" not in entry
    again = course_of(
        client.get("/study/today", params={"timezone": "Europe/Berlin"}).json(), course_id
    )
    assert [e["entry_id"] for e in again["entries"]] == [e["entry_id"] for e in course["entries"]]
    action = course["next_action"]
    assert action["kind"] == "entry" and action["entry_id"] == course["entries"][0]["entry_id"]
    assert "waiting" not in course


def test_starting_an_entry_issues_its_next_item(study):
    client, course_id = study
    course = course_of(client.get("/study/today").json(), course_id)
    entry = next(e for e in course["entries"] if e["item_ids"] and e["kind"] != "resume")
    response = client.post(
        f"/courses/{course_id}/study/attempts", json={"entry_id": entry["entry_id"]}
    )
    assert response.status_code == 201, response.text
    attempt = response.json()
    assert attempt["item"]["id"] == entry["item_id"] and attempt["mode"] == entry["mode"]
    if entry["hide_method_title"]:
        assert attempt["item"]["family_id"] is None
    stale = client.post(f"/courses/{course_id}/study/attempts", json={"entry_id": "pdeadbeef"})
    assert stale.status_code == 409


def test_unbuilt_courses_are_listed_as_not_ready(client):
    use_models(client, FakeStructured())
    course_id = client.post("/courses", json={"title": "Empty", "language": "en"}).json()["id"]
    course = course_of(client.get("/study/today").json(), course_id)
    assert course["ready"] is False and course["entries"] == []
    assert course["next_action"] == {
        "kind": "setup",
        "setup": "build_knowledge",
        "beyond_today": False,
    }


def test_bad_timezone_is_rejected(study):
    client, _ = study
    assert client.get("/study/today", params={"timezone": "Mars/Base"}).status_code == 422


def test_settings_round_trip_and_validate(study):
    client, _ = study
    assert client.get("/study/settings").json()["daily_minutes"] == 60
    saved = client.put("/study/settings", json={"daily_minutes": 90, "timezone": "Europe/Berlin"})
    assert saved.json() == {"daily_minutes": 90, "timezone": "Europe/Berlin"}
    course = client.get("/study/today").json()["courses"][0]
    assert (course["time_available"], course["time_basis"]) == (90, "default")
    bad = client.put("/study/settings", json={"daily_minutes": 90, "timezone": "Nowhere"})
    assert bad.status_code == 422
    assert client.put("/study/settings", json={"daily_minutes": -1}).status_code == 422


def test_overrides_are_logged(study):
    client, course_id = study
    url = f"/courses/{course_id}/study/overrides"
    assert client.post(url, json={"kind": "set_course_minutes"}).status_code == 422
    assert client.post(url, json={"kind": "set_course_minutes", "value": 20}).status_code == 204
    assert client.post(url, json={"kind": "skip_placement"}).status_code == 422  # system-owned
    concepts = client.get(f"/courses/{course_id}/knowledge/concepts").json()["concepts"]
    first = concepts[0]["id"]
    unknown = {"kind": "deprioritise", "concept_ids": ["nope"]}
    assert client.post(url, json=unknown).status_code == 422
    aside = {"kind": "deprioritise", "concept_ids": [first]}
    assert client.post(url, json=aside).status_code == 204
    course = course_of(client.get("/study/today").json(), course_id)
    assert (course["time_available"], course["time_basis"]) == (20, "pinned")
    learning = [e for e in course["entries"] if e["kind"] in ("learn", "lesson", "placement")]
    assert all(first not in e["concept_ids"] for e in learning)
    back = {"kind": "reprioritise", "concept_ids": [first]}
    assert client.post(url, json=back).status_code == 204
    core = {"kind": "set_relevance", "concept_ids": [first], "relevance": "core"}
    assert client.post(url, json={**core, "relevance": None}).status_code == 422
    assert client.post(url, json=core).status_code == 204
    views = client.get(f"/courses/{course_id}/knowledge/concepts").json()["concepts"]
    assert next(c for c in views if c["id"] == first)["owner_flags"]["relevance"] == "core"


def test_entry_start_uses_the_requested_timezone(study):
    client, course_id = study
    zone = "Pacific/Kiritimati"  # UTC+14: a different plan date than UTC for half the day
    course = course_of(client.get("/study/today", params={"timezone": zone}).json(), course_id)
    entry = next(e for e in course["entries"] if e["item_ids"] and e["kind"] != "resume")
    body = {"entry_id": entry["entry_id"], "timezone": zone}
    assert client.post(f"/courses/{course_id}/study/attempts", json=body).status_code == 201
    bad = {"entry_id": entry["entry_id"], "timezone": "Mars/Base"}
    assert client.post(f"/courses/{course_id}/study/attempts", json=bad).status_code == 422


def test_keep_going_offers_entries_beyond_todays_minutes(study):
    client, course_id = study
    url = f"/courses/{course_id}/study/overrides"
    assert client.post(url, json={"kind": "set_course_minutes", "value": 1}).status_code == 204
    course = course_of(client.get("/study/today").json(), course_id)
    assert course["more_available"] > 0
    assert course["next_action"]["beyond_today"] is True
    more = client.post("/study/today/more", json={"course_id": course_id, "minutes": 1})
    assert more.status_code == 200, more.text
    body = more.json()
    assert len(body["entries"]) == 1  # always at least one while any is offered
    assert body["available"] == course["more_available"] - 1
    entry = body["entries"][0]
    assert entry["entry_id"] == course["next_action"]["entry_id"]
    started = client.post(
        f"/courses/{course_id}/study/attempts", json={"entry_id": entry["entry_id"]}
    )
    assert started.status_code == 201, started.text
    missing = client.post("/study/today/more", json={"course_id": "nope"})
    assert missing.status_code == 404


def _codes_in(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    return set(re.findall(r'note\(\s*"([a-z_]+)"', text)) | set(
        re.findall(r'code="([a-z_]+)"', text)
    )


def test_every_plan_text_code_is_documented():
    root = Path(__file__).resolve().parents[3]
    src = root / "apps/api/src/lecturepilot"
    used = set().union(*(_codes_in(p) for p in [*src.glob("study/plan_*.py"),
                                                 src / "study_api/plan_text.py"]))  # fmt: skip
    used |= {"exam_today", "exam_passed", "resume_mock", "resume_sealed", "resume_worksheet"}
    used |= {"review", "learn", "lesson", "probe", "placement", "mixed", "error_review"}
    documented = set(
        re.findall(r"^\| `([a-z_]+)`", (root / "docs/study-plan-codes.md").read_text(), re.M)
    )
    assert used and used <= documented, sorted(used - documented)


def test_a_zero_minute_pin_closes_the_course(study):
    client, course_id = study
    before = course_of(client.get("/study/today").json(), course_id)
    entry_id = (before["entries"] or [{}])[0].get("entry_id")
    url = f"/courses/{course_id}/study/overrides"
    assert client.post(url, json={"kind": "set_course_minutes", "value": 0}).status_code == 204
    course = course_of(client.get("/study/today").json(), course_id)
    assert course["time_basis"] == "closed" and course["time_available"] == 0
    assert not course.get("entries") and not course.get("more_available")
    assert course["next_action"] is None and course["waiting"]["code"] == "paused"
    more = client.post("/study/today/more", json={"course_id": course_id, "minutes": 60})
    assert more.status_code == 200 and more.json()["entries"] == []
    issued = client.post(f"/courses/{course_id}/study/attempts", json={"entry_id": entry_id})
    assert issued.status_code != 201


def test_a_keep_going_lesson_opens_its_worked_example(study):
    from lecturepilot.study.events import PlanOverridden
    from lecturepilot.study_api.store import StudyStore

    from lecturepilot.study.ingest.paths import KnowledgePaths
    from lecturepilot.study.ingest.snapshot_store import write_snapshot
    from study_api_support import _item, private, snapshot

    client, course_id = study
    knowledge, materials = snapshot(course_id)  # a third sibling: the example keeps a spare
    extra = _item("fr-three", family="fam-ft", private=private("fr-three"))
    knowledge = knowledge.model_copy(update={"items": [*knowledge.items, extra]})
    write_snapshot(KnowledgePaths(client.app.state.layout, course_id), knowledge, materials, {}, {})
    store = StudyStore(client.app.state.layout, "local-owner", "s")
    legacy_skip = store.event(PlanOverridden, course_id, action="skip_placement")
    store.append(course_id, legacy_skip)  # placement over: learning comes next
    client.put("/study/settings", json={"daily_minutes": 1, "timezone": "UTC"})
    more = client.post("/study/today/more", json={"course_id": course_id, "minutes": 600})
    learn = [e for e in more.json()["entries"] if e.get("worked_example_item_id")]
    assert learn, more.json()
    example = learn[0]["worked_example_item_id"]
    url = f"/courses/{course_id}/study/worked-examples/{example}"
    assert client.get(url).status_code == 200
    issued = client.post(
        f"/courses/{course_id}/study/attempts", json={"entry_id": learn[0]["entry_id"]}
    )
    assert issued.status_code == 201


def test_placement_checks_are_numbered_in_delivery_order(study):
    client, course_id = study

    def checks() -> list[tuple[int, int]]:
        course = course_of(client.get("/study/today").json(), course_id)
        listed = course["entries"] + course["pending"]
        texts = [e["text"] for e in listed if e["kind"] == "placement"]
        return [(t["params"]["step"], t["params"]["of"]) for t in texts]

    first = checks()
    assert first and first == [(n, len(first)) for n in range(1, len(first) + 1)]
    course = course_of(client.get("/study/today").json(), course_id)
    probe = next(e for e in course["entries"] if e["kind"] == "placement")
    body = {"entry_id": probe["entry_id"], "item_id": probe["item_id"], "mode": "placement"}
    assert client.post(f"/courses/{course_id}/study/attempts", json=body).status_code == 201
    later = checks()
    assert all(step > 1 for step, _ in later)  # the started check keeps number 1
    assert [s for s, _ in later] == list(range(2, 2 + len(later)))
