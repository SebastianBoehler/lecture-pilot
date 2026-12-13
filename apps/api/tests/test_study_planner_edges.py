"""Table-driven planner edge cases."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from lecturepilot.study.events import PlanOverridden
from lecturepilot.study.plan_models import StudyBudget
from lecturepilot.study.planner import plan
from lecturepilot.study.replay import replay
from study_test_helpers import (
    T0,
    Stream,
    concept,
    course,
    item,
    knowledge,
    plan_input,
    plan_one,
    standard_kb,
)

DAY = timedelta(days=1)
TODAY = T0.date()  # 2026-12-01, `now` below is T0 + 6 h


def _started() -> Stream:
    s = Stream()
    s.add(PlanOverridden, T0 - 2 * DAY, action="skip_placement")
    s.attempt("t0", "a1", T0 - 2 * DAY)
    s.attempt("t1", "c1", T0 - 2 * DAY, met=(), unmet=("k1",))
    return s


NOW = T0 + timedelta(hours=6)


@pytest.mark.parametrize(
    ("exam", "status", "phase", "days", "has_entries"),
    [
        (TODAY + DAY, "active", "final_day", 1, True),
        (TODAY, "exam_today", "none", 0, False),
        (TODAY - DAY, "exam_passed", "none", 0, False),
        (None, "no_exam", "steady", None, True),
        (TODAY + 30 * DAY, "active", "acquisition", 30, True),
    ],
)
def test_exam_date_cases(exam, status, phase, days, has_entries) -> None:
    result = plan_one(_started(), standard_kb(), course(exam), NOW)
    assert (result.status, result.phase, result.days_remaining) == (status, phase, days)
    assert bool(result.entries) == has_entries
    assert all(e.due_on is None or exam is None or e.due_on < exam for e in result.entries)
    if not has_entries:
        assert result.minutes == 0 and result.messages


def test_exam_tomorrow_clips_due_dates_and_reviews_first() -> None:
    result = plan_one(_started(), standard_kb(), course(TODAY + DAY), NOW)
    assert all(s.due_on is None or s.due_on <= TODAY for s in result.schedule)
    assert [e.kind for e in result.entries if e.kind != "error_review"][0] == "review"
    assert any("Last study day" in m for m in result.messages)


def test_budget_too_small_triages_explicitly() -> None:
    result = plan_one(_started(), standard_kb(), course(TODAY + 10 * DAY), NOW, minutes=8)
    assert result.planned_minutes <= 8
    assert result.displaced
    assert any(m.startswith("Triage") for m in result.messages)
    planned = {c for e in result.entries for c in e.concept_ids}
    assert all(u.concept_id not in planned for u in result.uncovered_topics)


def test_budget_zero_plans_nothing_but_reports_why() -> None:
    result = plan_one(_started(), standard_kb(), course(TODAY + 10 * DAY), NOW, minutes=0)
    assert result.entries == [] and result.displaced


def test_two_courses_split_by_urgency_and_uncovered_weight() -> None:
    soon = course(TODAY + 3 * DAY, cid="c1")
    later = course(TODAY + 20 * DAY, cid="c2")
    kb2 = knowledge([concept("a")], [item("z1", ["a"])]).model_copy(update={"course_id": "c2"})
    inputs = [
        plan_input(_started(), standard_kb(), soon, NOW),
        plan_input(Stream(course_id="c2"), kb2, later, NOW),
    ]
    result = plan(inputs, NOW, StudyBudget(daily_minutes=90, timezone="UTC"))
    minutes = {a.course_id: a.minutes for a in result.allocations}
    assert sum(minutes.values()) == 90
    assert minutes["c1"] > minutes["c2"] > 0
    assert [c.course_id for c in result.courses] == ["c1", "c2"]
    assert all(a.reason for a in result.allocations)
    pinned = plan(
        inputs, NOW, StudyBudget(daily_minutes=90, timezone="UTC", course_minutes={"c2": 50})
    )
    assert {a.course_id: a.minutes for a in pinned.allocations} == {"c1": 40, "c2": 50}


def test_missed_days_are_overdue_not_backfilled() -> None:
    s = _started()  # c1 failed on 2026-11-29 -> due 2026-11-30
    later = NOW + 4 * DAY
    result = plan_one(s, standard_kb(), course(TODAY + 20 * DAY), later)
    reviews = [e for e in result.entries if e.family_id == "fc1"]
    assert len(reviews) == 1 and reviews[0].overdue_days == 5
    state = replay(s.events, standard_kb(), later)
    assert len(state.committed()) == 2  # nothing marked done for the missed days


def test_single_item_family_reports_needs_another_problem() -> None:
    kb = knowledge([concept("a")], [item("only", ["a"], family="solo")])
    s = Stream()
    s.add(PlanOverridden, T0 - 3 * DAY, action="skip_placement")
    s.attempt("t1", "only", T0 - 3 * DAY, met=(), unmet=("k1",))
    result = plan_one(s, kb, course(TODAY + 10 * DAY), NOW)
    review = next(e for e in result.entries if e.kind == "review")
    assert review.item_ids == ["only"] and "no independent credit" in review.reason
    assert [(n.concept_id, n.family_id) for n in result.needs_another_problem] == [("a", "solo")]
    assert "needs another problem" in result.needs_another_problem[0].reason


def test_dst_boundary_uses_local_dates() -> None:
    berlin = ZoneInfo("Europe/Berlin")  # DST ends 2026-10-25 03:00 local
    kb = knowledge([concept("a")], [item("p1", ["a"], family="f"), item("p2", ["a"], family="f")])
    s = Stream()
    s.add(PlanOverridden, datetime(2026, 10, 20, tzinfo=berlin), action="skip_placement")
    s.attempt("t1", "p1", datetime(2026, 10, 25, 0, 30, tzinfo=berlin), met=(), unmet=("k1",))
    now = datetime(2026, 10, 26, 0, 30, tzinfo=berlin)  # still 2026-10-25 in UTC
    crs = course(date(2026, 10, 27))
    result = plan_one(s, kb, crs, now, tz="Europe/Berlin")
    assert result.today == date(2026, 10, 26) and result.days_remaining == 1
    assert result.schedule[0].due_on == date(2026, 10, 26)
    assert [e.item_ids for e in result.entries if e.kind == "review"] == [["p2"]]
    utc = plan_one(s, kb, crs, now, tz="UTC")
    assert utc.today == date(2026, 10, 25) and utc.days_remaining == 2


def test_one_sleep_uses_local_days_and_real_hours_across_dst() -> None:
    berlin = ZoneInfo("Europe/Berlin")
    kb = knowledge([concept("a")], [item(f"p{n}", ["a"]) for n in (1, 2, 3, 4)])
    s = Stream()
    s.attempt("t1", "p1", datetime(2026, 10, 24, 20, 0, tzinfo=berlin))
    s.attempt("t2", "p2", datetime(2026, 10, 25, 7, 30, tzinfo=berlin))  # 12.5 h across DST
    s.attempt("t3", "p3", datetime(2026, 10, 25, 22, 30, tzinfo=berlin))  # same local day
    now = datetime(2026, 10, 30, tzinfo=berlin)
    assert replay(s.events, kb, now, "Europe/Berlin").concepts["a"].delayed_passes == 1
    assert replay(s.events, kb, now, "UTC").concepts["a"].delayed_passes == 1
    s.attempt("t4", "p4", datetime(2026, 10, 26, 10, 45, tzinfo=berlin))  # next day, 12 h+
    assert replay(s.events, kb, now, "Europe/Berlin").concepts["a"].state == (
        "demonstrated_after_delay"
    )


def test_plan_is_deterministic() -> None:
    def build():
        inputs = [plan_input(_started(), standard_kb(), course(TODAY + 9 * DAY), NOW)]
        return plan(inputs, NOW, StudyBudget(daily_minutes=45, timezone="Europe/Berlin"))

    assert build() == build()
    assert build().model_dump_json() == build().model_dump_json()


def test_plan_rejects_naive_time_and_duplicate_courses() -> None:
    inputs = [plan_input(_started(), standard_kb(), course(TODAY + 9 * DAY), NOW)]
    budget = StudyBudget(daily_minutes=45, timezone="UTC")
    with pytest.raises(ValueError):
        plan(inputs, NOW.replace(tzinfo=None), budget)
    with pytest.raises(ValueError):
        plan(inputs * 2, NOW, budget)


def test_course_daily_minutes_raise_the_default_budget_instead_of_being_capped() -> None:
    long_day = course(TODAY + 10 * DAY, daily_minutes=270)
    result = plan(
        [plan_input(_started(), standard_kb(), long_day, NOW)],
        NOW,
        StudyBudget(daily_minutes=60, timezone="UTC"),
    )
    (row,) = result.allocations
    assert (row.minutes, row.pinned) == (270, True)
    assert row.reason == "Pinned by you at 270 min/day"
