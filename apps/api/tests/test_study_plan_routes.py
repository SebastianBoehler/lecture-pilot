"""Today's plan over HTTP: entry ids, public text, method hiding, settings and overrides."""

from datetime import date, timedelta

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
    response = client.get("/study/today", params={"timezone": "Europe/Berlin", "locale": "de"})
    assert response.status_code == 200, response.text
    assert "SECRET" not in response.text
    today = response.json()
    assert today["timezone"] == "Europe/Berlin"
    course = course_of(today, course_id)
    assert course["ready"] and course["entries"]
    for entry in course["entries"]:
        assert entry["entry_id"].startswith("p") and entry["label"] and entry["public_reason"]
        if entry["hide_method_title"]:
            assert "reason" not in entry
    again = course_of(
        client.get("/study/today", params={"timezone": "Europe/Berlin"}).json(), course_id
    )
    assert [e["entry_id"] for e in again["entries"]] == [e["entry_id"] for e in course["entries"]]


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


def test_bad_timezone_is_rejected(study):
    client, _ = study
    assert client.get("/study/today", params={"timezone": "Mars/Base"}).status_code == 422


def test_settings_round_trip_and_validate(study):
    client, _ = study
    assert client.get("/study/settings").json()["daily_minutes"] == 60
    saved = client.put("/study/settings", json={"daily_minutes": 90, "timezone": "Europe/Berlin"})
    assert saved.json() == {"daily_minutes": 90, "timezone": "Europe/Berlin"}
    assert client.get("/study/today").json()["daily_minutes"] == 90
    bad = client.put("/study/settings", json={"daily_minutes": 90, "timezone": "Nowhere"})
    assert bad.status_code == 422
    assert client.put("/study/settings", json={"daily_minutes": -1}).status_code == 422


def test_overrides_are_logged(study):
    client, course_id = study
    url = f"/courses/{course_id}/study/overrides"
    assert client.post(url, json={"kind": "set_course_minutes"}).status_code == 422
    assert client.post(url, json={"kind": "set_course_minutes", "value": 20}).status_code == 204
    assert client.post(url, json={"kind": "skip_placement"}).status_code == 204


def test_entry_start_uses_the_requested_timezone(study):
    client, course_id = study
    zone = "Pacific/Kiritimati"  # UTC+14: a different plan date than UTC for half the day
    course = course_of(client.get("/study/today", params={"timezone": zone}).json(), course_id)
    entry = next(e for e in course["entries"] if e["item_ids"] and e["kind"] != "resume")
    body = {"entry_id": entry["entry_id"], "timezone": zone}
    assert client.post(f"/courses/{course_id}/study/attempts", json=body).status_code == 201
    bad = {"entry_id": entry["entry_id"], "timezone": "Mars/Base"}
    assert client.post(f"/courses/{course_id}/study/attempts", json=bad).status_code == 422


@pytest.mark.parametrize(
    "message",
    [
        "An open attempt needs 12 min beyond today's budget: finish it when you have time.",
        "About 20 min already done today; 40 of 60 min left.",
        "Placement is optional: skip it to start with worked examples instead. 2 more check(s) "
        "did not fit today.",
        "Review of 'Fourier' waits for the prerequisite check on 'Integrals' planned today",
        "Sealed paper (90 min) is reserved for 2027-01-10 to 2027-01-12.",
        "At 30 min/day, 2 topic(s) (exam weight 3.5) will not be reached before the exam: A, B",
    ],
)
def test_planner_messages_are_localised(message):
    from lecturepilot.study_api.plan_messages import localise

    assert localise(message, "en") == message
    german = localise(message, "de")
    assert german != message and "{" not in german
