from __future__ import annotations

from datetime import timedelta

import pytest

from lecturepilot.study.replay import replay
from study_test_helpers import T0, Stream, concept, item, knowledge

DAY = timedelta(days=1)
NOW = T0 + 30 * DAY


def _kb(**extra):
    items = [
        item("p1", ["a"], family="fa"),
        item("p2", ["a"], family="fa"),
        item("p3", ["a"], family="fa"),
        item("m1", ["a"], family="fm", form="recall"),
        item("m2", ["a"], family="fm", form="recall"),
        item("m3", ["a"], family="fm", form="recall"),
    ]
    return knowledge([concept("a")], items, **extra)


def _state(stream: Stream, kb=None, now=NOW):
    return replay(stream.events, kb or _kb(), now)


def test_no_events_means_untested() -> None:
    state = _state(Stream())
    assert state.concepts["a"].state == "untested"
    assert state.attempts == []


def test_fresh_unaided_pass_is_independent_once() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0)
    state = _state(s)
    assert state.concepts["a"].state == "independent_once"
    assert state.criteria["fa"]["k1"].state == "independent_once"
    record = state.attempt("t1")
    assert record.outcome == "passed" and record.fresh and not record.assisted


def test_assisted_pass_is_supported_only() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, help_level="cue")
    assert _state(s).concepts["a"].state == "supported"
    s.attempt("t2", "p2", T0 + 2 * DAY)
    assert _state(s).concepts["a"].state == "independent_once"


@pytest.mark.parametrize(
    ("items", "gap", "expected"),
    [
        (("p1", "p2", "p3"), 24 * 60, "demonstrated_after_delay"),  # learn, day 1, day 2
        (("p1", "p2", "p3"), 23 * 60, "demonstrated_after_delay"),  # next mornings, 23 h
        (("p1", "p2", "p3"), 11 * 60, "independent_once"),  # less than one sleep apart
        (("p1", "p2"), 3 * 24 * 60, "independent_once"),  # one later day is not mastery
        (("p1", "p1", "p1"), 3 * 24 * 60, "independent_once"),  # repeats: no new credit
        (("m1", "m2", "m3"), 24 * 60, "independent_once"),  # no applied pass in the pair
    ],
)
def test_demonstrated_after_delay_rules(items: tuple, gap: int, expected: str) -> None:
    s = Stream()
    for n, item_id in enumerate(items):
        s.attempt(f"t{n}", item_id, T0 + n * timedelta(minutes=gap))
    assert _state(s).concepts["a"].state == expected


def test_uncertain_and_disputed_grades_give_no_credit() -> None:
    from lecturepilot.study.events import GradeDisputed, GradeResolved

    s = Stream()
    s.attempt("t1", "p1", T0, uncertain=True)
    state = _state(s)
    assert state.concepts["a"].state == "untested"
    assert state.attempt("t1").unverified_reason == "uncertain grade"

    s = Stream()
    s.attempt("t1", "p1", T0)
    s.add(GradeDisputed, T0 + timedelta(hours=1), "p1", 1, attempt_id="t1")
    assert _state(s).concepts["a"].state == "untested"
    s.add(GradeResolved, T0 + timedelta(hours=2), "p1", 1, attempt_id="t1", resolution="upheld")
    assert _state(s).concepts["a"].state == "independent_once"


def test_owner_model_disagreement_is_a_dispute_until_resolved() -> None:
    from lecturepilot.study.events import GradeResolved

    s = Stream()
    s.attempt("t1", "p1", T0, met=("k1",))
    s.grade("t1", "p1", T0 + timedelta(hours=1), (), ("k1",), grader="owner")
    state = _state(s)
    assert state.attempt("t1").unverified_reason == "disputed"
    assert state.concepts["a"].state == "untested"
    s.add(
        GradeResolved,
        T0 + timedelta(hours=2),
        "p1",
        1,
        attempt_id="t1",
        resolution="overturned",
        criteria_met=[],
    )
    state = _state(s)
    assert state.attempt("t1").outcome == "failed"
    assert state.concepts["a"].state == "needs_work"


def test_self_mark_alone_never_counts_and_conflicts_with_model() -> None:
    from lecturepilot.study.events import SelfMarked

    s = Stream()
    s.attempt("t1", "p1", T0, met=None)
    s.add(SelfMarked, T0 + timedelta(minutes=6), "p1", 1, attempt_id="t1", criteria_met=["k1"])
    state = _state(s)
    assert state.concepts["a"].state == "untested"
    assert state.attempt("t1").unverified_reason == "self-marked only"
    s.grade("t1", "p1", T0 + timedelta(minutes=7), (), ("k1",))
    assert _state(s).attempt("t1").unverified_reason == "disputed"


def test_relearning_after_later_verified_unaided_failure_preserves_history() -> None:
    s = Stream()
    s.attempt("t1", "m1", T0)
    s.attempt("t2", "p1", T0 + DAY)
    s.attempt("t3", "p2", T0 + 2 * DAY)
    assert _state(s).concepts["a"].state == "demonstrated_after_delay"
    s.attempt("t4", "p3", T0 + 5 * DAY, met=(), unmet=("k1",))
    track = _state(s).concepts["a"]
    assert track.state == "relearning" and track.delayed_passes == 0
    assert [o.attempt_id for o in track.history] == ["t1", "t2", "t3", "t4"]
    assert [t.state for t in track.transitions] == [
        "independent_once",
        "demonstrated_after_delay",
        "relearning",
    ]
    s.attempt("t5", "m2", T0 + 6 * DAY)
    assert _state(s).concepts["a"].state == "independent_once"


def test_hint_tomorrow_neither_erases_nor_promotes_yesterdays_pass() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0)
    s.attempt("t2", "p2", T0 + 2 * DAY, help_level="worked_step")
    assert _state(s).concepts["a"].state == "independent_once"
    s.attempt("t3", "p3", T0 + 3 * DAY, help_level="cue", met=(), unmet=("k1",))
    assert _state(s).concepts["a"].state == "independent_once"


def test_could_not_start_is_a_verified_failure() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, could_not_start=True)
    state = _state(s)
    assert state.attempt("t1").outcome == "failed"
    assert state.concepts["a"].state == "needs_work"


def test_repeat_of_same_item_is_not_fresh_even_after_failure() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, met=(), unmet=("k1",))
    s.attempt("t2", "p1", T0 + 2 * DAY)
    state = _state(s)
    assert not state.attempt("t2").fresh
    assert state.concepts["a"].state == "supported"


def test_sibling_exposed_as_worked_example_is_no_longer_fresh() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, help_level="sibling_worked_example", help_source="p2")
    s.attempt("t2", "p2", T0 + 2 * DAY)
    state = _state(s)
    assert not state.attempt("t2").fresh
    assert state.concepts["a"].state == "supported"


def test_evidence_binds_to_attempted_item_revision() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, revision=1, met=("k1",))
    revised = knowledge(
        [concept("a")],
        [
            item("p1", ["a"], family="fa", revision=2, criteria=("k1", "k2")),
            item("p2", ["a"], family="fa"),
        ],
        item_history=[item("p1", ["a"], family="fa", revision=1)],
    )
    state = replay(s.events, revised, NOW)
    assert state.attempt("t1").outcome == "passed"  # judged against revision 1's rubric
    assert state.concepts["a"].state == "independent_once"
    s.attempt("t2", "p1", T0 + 2 * DAY, revision=2, met=("k1", "k2"))
    assert not replay(s.events, revised, NOW).attempt("t2").fresh

    unknown = knowledge([concept("a")], [item("p1", ["a"], family="fa", revision=2)])
    state = replay(s.events[:4], unknown, NOW)
    assert state.attempt("t1").unverified_reason == "unknown item revision"
    assert any("p1@1" in w for w in state.warnings)


def test_flagged_item_revision_gives_no_credit() -> None:
    from lecturepilot.study.events import ItemFlagged

    s = Stream()
    s.attempt("t1", "p1", T0)
    s.add(ItemFlagged, T0 + timedelta(hours=1), "p1", 1, reason="reference wrong")
    state = _state(s)
    assert state.attempt("t1").unverified_reason == "item flagged"
    assert ("p1", 1) in state.flagged_items


def test_grade_with_mismatched_rubric_is_unverified() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, met=("k1", "zz"))
    assert _state(s).attempt("t1").unverified_reason == "grade does not match rubric"


def test_criterion_tracks_share_ids_within_a_family() -> None:
    s = Stream()
    kb = knowledge(
        [concept("a")],
        [
            item("p1", ["a"], family="fa", criteria=("k1", "k2")),
            item("p2", ["a"], family="fa", criteria=("k1", "k2")),
            item("p3", ["a"], family="fa", criteria=("k1", "k2")),
        ],
    )
    s.attempt("t1", "p1", T0, met=("k1",), unmet=("k2",))
    s.attempt("t2", "p2", T0 + 2 * DAY, met=("k1",), unmet=("k2",))
    s.attempt("t3", "p3", T0 + 4 * DAY, met=("k1",), unmet=("k2",))
    state = replay(s.events, kb, NOW)
    assert state.criteria["fa"]["k1"].state == "demonstrated_after_delay"
    assert state.criteria["fa"]["k2"].state == "needs_work"
    assert state.concepts["a"].state == "needs_work"  # partial credit is not a pass


def test_events_after_now_are_ignored_and_course_mismatch_raises() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0)
    assert _state(s, now=T0 - DAY).attempts == []
    other = Stream(course_id="other")
    other.attempt("t1", "p1", T0)
    with pytest.raises(ValueError, match="course"):
        replay(other.events, _kb(), NOW)


def test_confidence_after_feedback_is_ignored() -> None:
    from lecturepilot.study.events import ConfidenceRated

    s = Stream()
    s.attempt("t1", "p1", T0)
    s.add(ConfidenceRated, T0 + timedelta(hours=1), "p1", 1, attempt_id="t1", confidence=4)
    state = _state(s)
    assert state.attempt("t1").confidence is None
    assert any("confidence" in w for w in state.warnings)


def test_open_attempt_is_reported() -> None:
    from lecturepilot.study.events import ItemIssued

    s = Stream()
    s.add(ItemIssued, T0, "p1", 1, attempt_id="t1", mode="new")
    state = _state(s)
    assert [a.attempt_id for a in state.open_attempts()] == ["t1"]
    assert state.concepts["a"].state == "untested"


def test_an_owner_only_overturn_is_never_independent_evidence() -> None:
    """A failed model job, then self-mark, dispute and overturn on three days: no machine
    grade ever confirmed the passes, so they schedule practice but earn no credit."""
    from lecturepilot.study.events import GradeDisputed, GradeResolved, SelfMarked

    s = Stream()
    for n, iid in enumerate(("p1", "p2", "p3")):
        at, aid = T0 + timedelta(days=n), f"t{n}"
        s.attempt(aid, iid, at, met=None)  # the model job failed: no grade
        s.add(SelfMarked, at + timedelta(minutes=6), iid, 1, attempt_id=aid, criteria_met=["k1"])
        s.add(GradeDisputed, at + timedelta(minutes=7), iid, 1, attempt_id=aid)
        s.add(GradeResolved, at + timedelta(minutes=8), iid, 1, attempt_id=aid,
              resolution="overturned", criteria_met=["k1"])  # fmt: skip
    state = _state(s)
    assert not any(a.verified for a in state.attempts)
    assert state.concepts["a"].state == "untested"
