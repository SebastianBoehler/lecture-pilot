"""Study days are recorded when an answer is committed: changing the settings timezone later
never reinterprets history, and one zone (the settings) decides what is eligible now."""

from __future__ import annotations

from datetime import UTC, date, datetime

from lecturepilot.study.replay import replay
from study_test_helpers import Stream, concept, item, knowledge

MON_A = datetime(2026, 11, 30, 7, 0, tzinfo=UTC)  # Berlin Mon 08:00, Sydney Mon 18:00
MON_B = datetime(2026, 11, 30, 20, 0, tzinfo=UTC)  # Berlin Mon 21:00, Sydney Tue 07:00
TUE_C = datetime(2026, 12, 1, 20, 30, tzinfo=UTC)  # Berlin Tue 21:30, Sydney Wed 07:30
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def three_passes(days: list[date] | None) -> Stream:
    s = Stream()
    for n, (ts, iid) in enumerate(((MON_A, "p1"), (MON_B, "p2"), (TUE_C, "p3"))):
        commit = {"study_day": days[n], "study_timezone": "Europe/Berlin"} if days else None
        s.attempt(f"t{n}", iid, ts, commit=commit)
    return s


def snapshot():
    return knowledge([concept("p")], [item(f"p{n}", ["p"]) for n in (1, 2, 3)])


def test_a_later_timezone_change_never_masters_past_work() -> None:
    berlin = [date(2026, 11, 30), date(2026, 11, 30), date(2026, 12, 1)]
    recorded = three_passes(berlin)
    for zone in ("Europe/Berlin", "Australia/Sydney"):
        state = replay(recorded.events, snapshot(), NOW, zone)
        assert state.concepts["p"].state == "independent_once", zone
    legacy = three_passes(None)  # no recorded day: the settings zone decides
    assert replay(legacy.events, snapshot(), NOW, "Australia/Sydney").concepts["p"].state == (
        "demonstrated_after_delay"
    )


def test_the_settings_zone_decides_the_plan_whatever_the_request_says(client) -> None:
    from study_api_support import seed

    seed(client)
    client.put("/study/settings", json={"daily_minutes": 30, "timezone": "Europe/Berlin"})
    today = client.get("/study/today", params={"timezone": "Pacific/Kiritimati"})
    assert today.status_code == 200 and today.json()["timezone"] == "Europe/Berlin"
