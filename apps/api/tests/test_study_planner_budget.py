"""Planner budget, starvation, sealed paper, mock bounds and placement (I6, I7, I9, I10, nit 1)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from lecturepilot.study.events import ItemFlagged, ItemIssued, PlanOverridden
from lecturepilot.study.knowledge import Anchor
from lecturepilot.study.plan_models import StudyBudget
from lecturepilot.study.planner import plan
from study_test_helpers import (
    codes,
    T0,
    UTC,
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
EXAM = date(2026, 12, 21)


def _skip(s: Stream) -> Stream:
    s.add(PlanOverridden, T0 - 10 * DAY, action="skip_placement")
    return s


def _at(day: int, hour: int = 8) -> datetime:
    return datetime(2026, 12, 1, hour, tzinfo=UTC) + day * DAY


# -- I6: starvation ---------------------------------------------------------------------------
def test_recurring_failed_review_does_not_starve_new_work_forever() -> None:
    kb = knowledge(
        [concept("a"), concept("n")],
        [item(f"a{k}", ["a"], family="fa", est=4) for k in range(1, 9)]
        + [item(f"n{k}", ["n"], family="fn", est=4) for k in (1, 2, 3)],
    )
    s = _skip(Stream())
    s.attempt("t0", "a1", _at(-1, 9), met=(), unmet=("k1",))
    kinds_by_day = []
    for day in range(6):
        result = plan_one(s, kb, course(None), _at(day), minutes=9)
        kinds_by_day.append([e.kind for e in result.entries])
        for n, entry in enumerate(result.entries):
            if entry.kind == "review":
                s.attempt(
                    f"r{day}{n}",
                    entry.item_ids[0],
                    _at(day, 9),
                    met=(),
                    unmet=("k1",),
                    mode="review",
                )
            if entry.kind == "learn":
                return  # new work got its turn
    raise AssertionError(f"new work starved: {kinds_by_day}")


def test_error_recap_never_displaces_a_due_review() -> None:
    s = _skip(Stream())
    s.attempt("t0", "a1", T0, met=(), unmet=("k1",), named_error="sign error")
    s.attempt("t1", "c1", T0 + 14 * DAY, met=(), unmet=("k1",))
    result = plan_one(s, standard_kb(), course(EXAM), T0 + 18 * DAY, minutes=6)
    assert [e.kind for e in result.entries] == ["review"]


def test_overdue_success_ages_ahead_of_a_fresh_failure() -> None:
    s = _skip(Stream())
    s.attempt("t0", "c1", T0 - 9 * DAY)
    s.attempt("t1", "a1", T0 - DAY, met=(), unmet=("k1",))
    result = plan_one(s, standard_kb(), course(None), T0, minutes=6)
    assert [e.family_id for e in result.entries] == ["fc1"]


# -- I7: allocation ---------------------------------------------------------------------------
def _tiny(cid: str):
    kb = knowledge([concept("a")], [item(f"{cid}-x", ["a"], est=2), item(f"{cid}-y", ["a"], est=2)])
    return kb.model_copy(update={"course_id": cid})


def test_each_course_plans_within_its_own_time() -> None:
    inputs = [
        plan_input(Stream(course_id=c), _tiny(c), course(EXAM, cid=c), T0)
        for c in ("c1", "c2", "c3")
    ]
    result = plan(inputs, T0, StudyBudget(default_minutes=9, timezone="UTC"))
    assert [(a.minutes, a.basis) for a in result.allocations] == [(9, "default")] * 3
    assert result.daily_minutes == 27
    assert all(0 < c.planned_minutes <= 9 for c in result.courses)


def test_time_available_is_learned_from_measured_study_days() -> None:
    s = _skip(Stream())
    for day, (iid, secs) in enumerate([("a1", 600), ("b1", 1200), ("c1", 300)]):
        s.attempt(f"t{day}", iid, T0 + day * DAY, elapsed_s=secs)
    inputs = [plan_input(s, standard_kb(), course(EXAM), T0 + 3 * DAY)]
    result = plan(inputs, T0 + 3 * DAY, StudyBudget(default_minutes=10, timezone="UTC"))
    (row,) = result.allocations
    # measured answer time (capped at 3x the 4-min estimate) + 2 min correction per day
    assert (row.minutes, row.basis) == (12, "learned")  # median of 12, 14 and 7
    roomy = plan(inputs, T0 + 3 * DAY, StudyBudget(default_minutes=60, timezone="UTC"))
    assert (roomy.allocations[0].minutes, roomy.allocations[0].basis) == (60, "default")


def test_open_attempt_beyond_the_budget_is_pending_not_funded() -> None:
    s = _skip(Stream())
    s.add(ItemIssued, T0 - DAY, "c1", 1, attempt_id="open", mode="new")
    result = plan_one(s, standard_kb(), course(EXAM), T0, minutes=0)
    assert result.entries == [] and result.planned_minutes == 0
    assert [e.attempt_ids for e in result.pending] == [["open"]]
    assert "open_attempt_over_budget" in codes(result.messages)


def test_work_already_done_today_is_subtracted() -> None:
    s = _skip(Stream())
    s.attempt("t0", "a1", T0)
    s.attempt("t1", "c1", T0 + timedelta(hours=1))
    result = plan_one(s, standard_kb(), course(EXAM), T0 + timedelta(hours=3), minutes=20)
    assert result.spent_today_minutes == 14  # measured 5 min + 2 min correction, twice
    assert result.planned_minutes <= 6


# -- I9: sealed paper -------------------------------------------------------------------------
def _sealed_kb():
    kb = standard_kb()
    anchor = [Anchor(material_digest="exam-2025", page=1)]
    sealed = [
        item(
            f"s{n}", ["a"], family="fs", origin="past_exam", est=10, status="sealed", anchors=anchor
        )
        for n in (1, 2)
    ]
    return knowledge(kb.concepts, [*kb.items, *sealed])


def _passed() -> Stream:
    s = _skip(Stream())
    for n, iid in enumerate(["a1", "b1", "c1", "d1"]):
        s.attempt(f"p{n}", iid, T0 - 5 * DAY + n * timedelta(hours=1))
    return s


SEALED_DAY = T0 + 17 * DAY  # exam - 3 d


def test_partial_sealed_paper_resumes_only_outstanding_items() -> None:
    s = _passed()
    s.add(ItemIssued, SEALED_DAY - DAY, "s1", 1, attempt_id="o1", mode="sealed_mock")
    result = plan_one(s, _sealed_kb(), course(EXAM), SEALED_DAY, minutes=120)
    # The open sealed attempt is resumed with its mock (the API lists open sets), never alone.
    assert not [e for e in result.entries if e.kind == "resume"]
    assert [e.item_ids for e in result.entries if e.kind == "sealed_mock"] == [["s2"]]


def test_flagged_sealed_item_is_dropped_with_a_message() -> None:
    s = _passed()
    s.add(ItemIssued, SEALED_DAY - DAY, "s1", 1, attempt_id="o1", mode="sealed_mock")
    s.add(ItemFlagged, SEALED_DAY - DAY + timedelta(minutes=1), "s2", 1, reason="illegible")
    result = plan_one(s, _sealed_kb(), course(EXAM), SEALED_DAY, minutes=120)
    assert not [e for e in result.entries if e.kind == "sealed_mock"]
    flagged = [m for m in result.messages if m.code == "sealed_flagged_left_out"]
    assert [m.params for m in flagged] == [{"count": 1}]  # no raw ids in learner text


def test_one_committed_sealed_item_does_not_complete_the_paper() -> None:
    s = _passed()
    s.attempt("x1", "s1", SEALED_DAY - DAY, mode="sealed_mock")
    result = plan_one(s, _sealed_kb(), course(EXAM), SEALED_DAY, minutes=120)
    assert [e.item_ids for e in result.entries if e.kind == "sealed_mock"] == [["s2"]]


def test_untouched_course_in_the_sealed_window_gets_the_paper_not_placement() -> None:
    result = plan_one(Stream(), _sealed_kb(), course(EXAM), SEALED_DAY, minutes=120)
    assert result.phase != "placement"
    assert any(e.kind == "sealed_mock" for e in result.entries)


# -- I10: mock bounds and the last day --------------------------------------------------------
def test_mock_needs_at_least_the_minimum_timed_work() -> None:
    kb = knowledge(
        [concept("a"), concept("b")],
        [item(f"{c}{n}", [c], family=f"f{c}", est=4) for c in "ab" for n in (1, 2, 3)],
    )
    s = _skip(Stream())
    s.attempt("t0", "a1", T0 - 5 * DAY)
    s.attempt("t1", "b1", T0 - 5 * DAY)
    result = plan_one(s, kb, course(EXAM), T0 + 16 * DAY, minutes=120)
    assert not [e for e in result.entries if e.kind == "mock"]


def test_last_day_caps_new_work_and_reports_no_mixed_share() -> None:
    s = _skip(Stream())
    s.attempt("t0", "a1", T0 + 15 * DAY)
    result = plan_one(s, standard_kb(), course(EXAM), T0 + 19 * DAY, minutes=30)
    new = sum(e.est_minutes for e in result.entries if e.kind in ("learn", "lesson", "probe"))
    assert new <= 6
    assert result.mixed_share == 0.0


# -- nit 1: placement -------------------------------------------------------------------------
def test_placement_uses_the_median_of_all_weights() -> None:
    kb = knowledge(
        [concept("hi", 10.0), concept("lo", 1.0)],
        [item(f"{c}{n}", [c], family=f"f{c}") for c in ("hi", "lo") for n in (1, 2)],
    )
    result = plan_one(Stream(), kb, course(EXAM), T0)
    probes = [e.concept_ids for e in result.entries if e.kind == "placement"]
    assert probes == [["hi"]]
    assert [e.kind for e in result.entries] == ["placement", "learn"]  # teaching from the start


def test_placement_continues_the_same_day_until_its_checks_are_done() -> None:
    s = Stream()
    s.attempt("t0", "a1", T0, mode="placement")
    result = plan_one(s, standard_kb(), course(EXAM), T0 + timedelta(hours=1))
    assert [e.concept_ids[0] for e in result.entries if e.kind == "placement"] == ["b", "d"]
    tomorrow = plan_one(s, standard_kb(), course(EXAM), T0 + DAY)
    assert [e.concept_ids[0] for e in tomorrow.entries if e.kind == "placement"] == ["b", "d"]
    s.attempt("t1", "c1", T0 + timedelta(hours=2))  # other work today: placement still runs
    later = plan_one(s, standard_kb(), course(EXAM), T0 + DAY + timedelta(hours=1))
    assert not [e for e in later.entries if e.kind == "placement"]  # over from day two
