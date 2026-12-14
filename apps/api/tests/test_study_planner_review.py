"""Planner item reservation, probes, family coverage, clipping and self-marks (I3-I5, I8, I11)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from lecturepilot.study.events import (
    HelpOpened,
    ItemFlagged,
    ItemIssued,
    PlanOverridden,
    SelfMarked,
)
from lecturepilot.study.knowledge import McqChoice
from lecturepilot.study.plan_models import CoursePlanInput, StudyBudget
from lecturepilot.study.planner import plan
from lecturepilot.study.replay import replay
from study_test_helpers import T0, Stream, codes, concept, course, item, knowledge, plan_one

DAY = timedelta(days=1)
EXAM = date(2026, 12, 21)


def _skip(s: Stream) -> Stream:
    s.add(PlanOverridden, T0 - 5 * DAY, action="skip_placement")
    return s


def _used(result) -> list[str]:
    ids = [i for e in result.entries for i in e.item_ids]
    return ids + [e.worked_example_item_id for e in result.entries if e.worked_example_item_id]


# -- I3: reservation --------------------------------------------------------------------------
def test_worked_example_never_spends_the_families_last_fresh_sibling() -> None:
    kb = knowledge([concept("a")], [item("a1", ["a"], family="fa"), item("a2", ["a"], family="fa")])
    learn = next(e for e in plan_one(_skip(Stream()), kb, course(EXAM), T0).entries)
    assert learn.kind == "learn" and learn.worked_example_item_id is None
    assert "lesson page first" in learn.reason


def test_already_exposed_item_is_the_preferred_worked_example() -> None:
    kb = knowledge(
        [concept("a")],
        [item(f"a{n}", ["a"], family="fa") for n in (1, 2, 3)],
    )
    s = _skip(Stream())
    s.add(HelpOpened, T0 - DAY, level="solution", before_commit=False, source_item_id="a3")
    learn = next(e for e in plan_one(s, kb, course(EXAM), T0).entries if e.kind == "learn")
    assert learn.worked_example_item_id == "a3"


def test_mixed_work_never_takes_the_item_reserved_for_the_delayed_check() -> None:
    kb = knowledge([concept("a")], [item("a1", ["a"], family="fa"), item("a2", ["a"], family="fa")])
    s = Stream()
    s.attempt("t1", "a1", T0, mode="placement")
    for hours in (3, 8):
        result = plan_one(s, kb, course(EXAM), T0 + timedelta(hours=hours))
        assert "a2" not in _used(result)


def test_example_and_targets_never_share_an_item_and_open_items_are_not_examples() -> None:
    kb = knowledge(
        [concept("x"), concept("y")],
        [
            item("x1", ["x"], family="fx"),
            item("x2", ["x"], family="fx"),
            item("s1", ["x", "y"], family="fs"),
            item("s2", ["x", "y"], family="fs"),
        ],
    )
    result = plan_one(_skip(Stream()), kb, course(EXAM), T0, minutes=200)
    used = _used(result)
    assert len(used) == len(set(used))
    s = _skip(Stream())
    s.add(ItemIssued, T0 - DAY, "x2", 1, attempt_id="open", mode="new")
    result = plan_one(s, kb, course(EXAM), T0, minutes=200)
    assert all(e.worked_example_item_id != "x2" for e in result.entries)


# -- I4: probes -------------------------------------------------------------------------------
def _probe_kb(with_p_items: bool = True):
    concepts = [
        concept("p", 1.0),
        concept("q", 1.0),
        concept("a", 3.0, prerequisites=["p"]),
        concept("b", 2.0, prerequisites=["q"]),
    ]
    items = [item(f"{c}{n}", [c], family=f"f{c}") for c in "abq" for n in (1, 2, 3, 4)]
    if with_p_items:
        items += [item(f"p{n}", ["p"], family="fp") for n in (1, 2)]
    return knowledge(concepts, items)


def _fail_twice(s: Stream, cid: str, start) -> None:
    s.attempt(f"{cid}-f1", f"{cid}1", start, met=(), unmet=("k1",))
    s.attempt(f"{cid}-f2", f"{cid}2", start + timedelta(hours=1), met=(), unmet=("k1",))


def _probe_stream() -> Stream:
    s = _skip(Stream())
    _fail_twice(s, "a", T0)
    _fail_twice(s, "b", T0)
    return s


def test_one_probe_at_a_time_bound_to_its_failed_concept() -> None:
    result = plan_one(_probe_stream(), _probe_kb(), course(EXAM), T0 + DAY, minutes=300)
    probes = [e for e in result.entries if e.kind == "probe"]
    assert [p.concept_ids for p in probes] == [["p"]]
    assert not any(e.kind == "review" and {"a", "b"} & set(e.concept_ids) for e in result.entries)
    assert any(m.code == "review_waits_probe" and m.params["prerequisite"] == "Q" for m in
               result.messages)  # fmt: skip


def test_committing_one_probe_releases_only_its_own_review() -> None:
    s = _probe_stream()
    s.attempt("probe-p", "p1", T0 + DAY + timedelta(hours=1), mode="probe")
    result = plan_one(s, _probe_kb(), course(EXAM), T0 + DAY + timedelta(hours=2), minutes=300)
    reviewed = {c for e in result.entries if e.kind == "review" for c in e.concept_ids}
    assert "a" in reviewed and "b" not in reviewed
    assert [e.concept_ids for e in result.entries if e.kind == "probe"] == [["q"]]


def test_a_completed_probe_covers_the_streak_until_a_pass() -> None:
    s = _probe_stream()
    s.attempt("probe-p", "p1", T0 + DAY + timedelta(hours=1), mode="probe")
    s.attempt("a-f3", "a3", T0 + 2 * DAY, met=(), unmet=("k1",))
    result = plan_one(s, _probe_kb(), course(EXAM), T0 + 3 * DAY, minutes=300)
    assert not any(e.kind == "probe" and e.concept_ids == ["p"] for e in result.entries)


def test_missing_probe_item_is_reported_and_does_not_hold_the_review() -> None:
    s = _skip(Stream())
    _fail_twice(s, "a", T0)
    result = plan_one(s, _probe_kb(False), course(EXAM), T0 + DAY, minutes=300)
    assert any(e.kind == "review" and "a" in e.concept_ids for e in result.entries)
    assert any(n.concept_id == "p" for n in result.needs_another_problem)
    assert "review_waits_probe_today" not in codes(result.messages)


def test_displaced_probe_says_so() -> None:
    result = plan_one(_probe_stream(), _probe_kb(), course(EXAM), T0 + DAY, minutes=4)
    assert not any(e.kind == "probe" for e in result.entries)
    assert any(m.code == "probe_did_not_fit" and m.params["title"] == "P" for m in
               result.messages)  # fmt: skip


# -- I5: family coverage ----------------------------------------------------------------------
def test_due_review_covers_its_concept_on_the_last_day() -> None:
    kb = knowledge(
        [concept("a"), concept("b")],
        [
            item("a1", ["a"], family="fmix"),
            item("b1", ["b"], family="fmix"),
            item("a2", ["a"], family="fa2"),
            item("a3", ["a"], family="fa2"),
        ],
    )
    s = _skip(Stream())
    s.attempt("t1", "a1", T0)
    result = plan_one(s, kb, course(date(2026, 12, 3)), T0 + DAY, minutes=200)
    reviewed = {c for e in result.entries if e.kind == "review" for c in e.concept_ids}
    assert "a" in reviewed


def test_flagged_single_item_family_does_not_strand_its_concept() -> None:
    kb = knowledge(
        [concept("a")],
        [item("a1", ["a"], family="solo"), item("a2", ["a"], family="fa2")],
    )
    s = _skip(Stream())
    s.attempt("t1", "a1", T0)
    s.add(ItemFlagged, T0 + timedelta(hours=1), "a1", 1, reason="wrong key")
    result = plan_one(s, kb, course(EXAM), T0 + DAY)
    assert any("a2" in e.item_ids for e in result.entries)


# -- I8: clipping and selection ---------------------------------------------------------------
def test_zero_day_rehearsal_needs_a_fresh_item_or_says_why() -> None:
    kb = knowledge(
        [concept("a"), concept("b", prerequisites=["a"])],
        [item("a1", ["a"], family="fa"), item("a2", ["a"], family="fa")]
        + [item(f"b{n}", ["b"], family="fb") for n in (1, 2, 3)],
    )
    s = _skip(Stream())
    s.attempt("t0", "a1", T0 - 2 * DAY, met=(), unmet=("k1",))
    s.attempt("tb1", "b1", T0 - 2 * DAY + timedelta(hours=2), met=(), unmet=("k1",))
    s.attempt("tb2", "b2", T0 - DAY, met=(), unmet=("k1",))
    s.attempt("t1", "a1", T0)  # repeat pass on the last study day
    result = plan_one(s, kb, course(date(2026, 12, 2)), T0 + timedelta(hours=3), minutes=200)
    reviews = [e for e in result.entries if e.kind == "review" and e.family_id == "fa"]
    assert all(e.item_ids != ["a1"] for e in reviews)
    probe = [e for e in result.entries if e.kind == "probe"]
    assert probe and probe[0].item_ids == ["a2"]
    assert "probe_is_rehearsal" in codes(result.messages)


def test_plan_rejects_a_state_replayed_past_the_planning_instant() -> None:
    kb = knowledge([concept("a")], [item("a1", ["a"]), item("a2", ["a"], family="fam-a1")])
    s = Stream()
    s.attempt("t1", "a1", T0 + 5 * DAY)
    state = replay(s.events, kb, T0 + 5 * DAY)
    data = CoursePlanInput(course=course(date(2026, 12, 4)), knowledge=kb, state=state)
    with pytest.raises(ValueError, match="future"):
        plan([data], T0, StudyBudget(default_minutes=30, timezone="UTC"))


# -- I11: self-marks and assistance -----------------------------------------------------------
def test_self_ticks_after_a_machine_failure_come_back_next_day() -> None:
    kb = knowledge([concept("a")], [item(f"a{n}", ["a"], family="fa") for n in (1, 2)])
    s = _skip(Stream())
    s.attempt("t1", "a1", T0, met=(), unmet=("k1",))
    s.add(SelfMarked, T0 + timedelta(hours=1), "a1", 1, attempt_id="t1", criteria_met=["k1"])
    sched = plan_one(s, kb, course(EXAM), T0 + DAY).schedule[0]
    assert sched.rule == "unverified" and sched.due_on == date(2026, 12, 2)


def test_self_marked_success_needs_the_exact_rubric() -> None:
    kb = knowledge([concept("a")], [item(f"a{n}", ["a"], family="fa") for n in (1, 2)])
    s = _skip(Stream())
    s.attempt("t1", "a1", T0, met=None)
    s.add(SelfMarked, T0 + timedelta(hours=1), "a1", 1, attempt_id="t1", criteria_met=["k1", "x"])
    assert plan_one(s, kb, course(EXAM), T0 + DAY).schedule[0].rule == "unverified"


def test_assisted_low_confidence_mcq_keeps_the_without_choices_instruction() -> None:
    choices = [McqChoice(id="x", text="X"), McqChoice(id="y", text="Y")]
    kb = knowledge(
        [concept("a")],
        [
            item("m1", ["a"], family="fm", form="mcq", choices=choices, private={"mcq_key": "x"}),
            item("m2", ["a"], family="fm", form="recall"),
        ],
    )
    s = _skip(Stream())
    s.attempt("t1", "m1", T0, confidence=1, grader="deterministic", help_level="cue")
    sched = plan_one(s, kb, course(EXAM), T0 + DAY).schedule[0]
    assert (sched.rule, sched.variant) == ("assisted_success", "without_choices")


def test_a_probe_never_offers_an_item_answered_earlier_the_same_day() -> None:
    """The prerequisite's only items were answered today: the probe is reported missing,
    not shown as a check that cannot start."""
    s = _skip(Stream())
    s.attempt("p-1", "p1", T0, met=(), unmet=("k1",))
    s.attempt("p-2", "p2", T0 + timedelta(minutes=5), met=(), unmet=("k1",))
    _fail_twice(s, "a", T0 + timedelta(minutes=10))
    result = plan_one(s, _probe_kb(), course(EXAM), T0 + timedelta(hours=3), minutes=300)
    assert not [e for e in result.entries if e.kind == "probe"]
