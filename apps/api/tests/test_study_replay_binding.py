"""Replay of malformed or adversarial histories (review B1-B4, I1, I12)."""

from __future__ import annotations

from datetime import timedelta

from lecturepilot.study.events import (
    AnswerCommitted,
    ConfidenceRated,
    GradeDisputed,
    GradeResolved,
    HelpOpened,
    ItemIssued,
    ReferenceRevealed,
    SelfMarked,
)
from lecturepilot.study.replay import replay
from study_test_helpers import T0, Stream, concept, item, knowledge

DAY = timedelta(days=1)
NOW = T0 + 30 * DAY


def _kb(**extra):
    items = [item(f"p{n}", ["a"], family="fa") for n in (1, 2, 3)]
    return knowledge([concept("a")], items, **extra)


def _commit(s: Stream, attempt: str, item_id: str, ts, revision: int = 1) -> None:
    s.add(
        AnswerCommitted,
        ts,
        item_id,
        revision,
        attempt_id=attempt,
        answer_ref=f"answers/{attempt}.md",
        could_not_start=False,
        elapsed_s=60,
    )


def _passed_then(s: Stream) -> None:
    s.attempt("t1", "p1", T0)


# -- B1: binding -----------------------------------------------------------------------------
def test_commit_for_a_different_item_than_issued_earns_nothing() -> None:
    s = Stream()
    _passed_then(s)
    s.add(ItemIssued, T0 + DAY, "p2", 1, attempt_id="t2", mode="review")
    _commit(s, "t2", "p2", T0 + DAY + timedelta(minutes=5), revision=2)  # B@2 vs issued B@1
    s.grade("t2", "p2", T0 + DAY + timedelta(minutes=6), ("k1",), revision=2)
    state = replay(s.events, _kb(), NOW)
    assert state.attempt("t2").outcome == "unverified"
    assert state.attempt("t2").unverified_reason == "committed for a different item than issued"
    assert state.concepts["a"].state == "independent_once"


def test_grade_naming_another_item_is_ignored() -> None:
    s = Stream()
    _passed_then(s)
    s.add(ItemIssued, T0 + DAY, "p2", 1, attempt_id="t2", mode="review")
    _commit(s, "t2", "p2", T0 + DAY + timedelta(minutes=5))
    s.grade("t2", "p3", T0 + DAY + timedelta(minutes=6), ("k1",))  # stale callback for C
    state = replay(s.events, _kb(), NOW)
    assert state.attempt("t2").unverified_reason == "ungraded"
    assert any("names a different item" in w for w in state.warnings)


def test_commit_without_issue_is_neither_credit_nor_failure() -> None:
    s = Stream()
    _passed_then(s)
    s.add(ReferenceRevealed, T0 + DAY, "p2", 1, attempt_id="ghost")  # ignored: unknown
    _commit(s, "ghost", "p2", T0 + DAY + timedelta(minutes=1))
    s.grade("ghost", "p2", T0 + DAY + timedelta(minutes=2), ("k1",))
    state = replay(s.events, _kb(), NOW)
    assert state.attempt("ghost").unverified_reason == "committed without an issue event"
    assert state.concepts["a"].state == "independent_once"


# -- B2: help across tabs and false flags -----------------------------------------------------
def test_help_on_an_open_tab_makes_a_second_tab_assisted() -> None:
    s = Stream()
    _passed_then(s)
    day = T0 + DAY
    s.add(ItemIssued, day, "p2", 1, attempt_id="tab1", mode="review")
    s.add(HelpOpened, day + timedelta(minutes=1), "p2", 1, attempt_id="tab1", level="cue",
          before_commit=True)  # fmt: skip
    s.attempt("tab2", "p2", day + timedelta(minutes=2), mode="review")
    state = replay(s.events, _kb(), NOW)
    assert state.attempt("tab2").assisted
    assert state.concepts["a"].state == "independent_once"


def test_pre_commit_help_flagged_after_commit_still_counts_as_assisted() -> None:
    s = Stream()
    _passed_then(s)
    day = T0 + DAY
    s.add(ItemIssued, day, "p2", 1, attempt_id="t2", mode="review")
    s.add(HelpOpened, day + timedelta(minutes=1), "p2", 1, attempt_id="t2", level="cue",
          before_commit=False)  # fmt: skip
    _commit(s, "t2", "p2", day + timedelta(minutes=5))
    s.grade("t2", "p2", day + timedelta(minutes=6), ("k1",))
    state = replay(s.events, _kb(), NOW)
    assert state.attempt("t2").assisted
    assert state.help[0].before_commit
    assert any("the log says True" in w for w in state.warnings)
    assert state.concepts["a"].state == "independent_once"


def test_post_commit_hint_keeps_earlier_credit_and_starts_feedback() -> None:
    s = Stream()
    s.add(ItemIssued, T0, "p1", 1, attempt_id="t1", mode="new")
    _commit(s, "t1", "p1", T0 + timedelta(minutes=5))
    s.add(HelpOpened, T0 + timedelta(minutes=5, seconds=1), "p1", 1, attempt_id="t1",
          level="solution", before_commit=False)  # fmt: skip
    s.add(ConfidenceRated, T0 + timedelta(minutes=6), "p1", 1, attempt_id="t1", confidence=4)
    s.grade("t1", "p1", T0 + timedelta(minutes=7), ("k1",))
    state = replay(s.events, _kb(), NOW)
    record = state.attempt("t1")
    assert not record.assisted and record.confidence is None  # I12: rated after feedback
    assert state.concepts["a"].state == "independent_once"


# -- B3: adjudication -------------------------------------------------------------------------
def test_orphan_overturn_without_a_grade_creates_no_credit() -> None:
    s = Stream()
    _passed_then(s)
    s.attempt("t2", "p2", T0 + DAY, met=None)
    s.add(GradeResolved, T0 + DAY + timedelta(hours=1), "p2", 1, attempt_id="t2",
          resolution="overturned", criteria_met=["k1"])  # fmt: skip
    state = replay(s.events, _kb(), NOW)
    assert state.attempt("t2").unverified_reason == "ungraded"
    assert state.concepts["a"].state == "independent_once"


def test_upheld_needs_a_grade_that_covers_the_rubric() -> None:
    s = Stream()
    _passed_then(s)
    s.attempt("t2", "p2", T0 + DAY, met=("k1",), unmet=("zz",))
    s.add(GradeResolved, T0 + DAY + timedelta(hours=1), "p2", 1, attempt_id="t2",
          resolution="upheld")  # fmt: skip
    state = replay(s.events, _kb(), NOW)
    assert state.attempt("t2").unverified_reason == "grade does not match rubric"
    assert state.concepts["a"].state == "independent_once"


def test_matching_self_mark_does_not_silently_clear_a_dispute() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, met=("k1",))
    s.add(SelfMarked, T0 + timedelta(hours=1), "p1", 1, attempt_id="t1", criteria_met=[])
    s.add(SelfMarked, T0 + timedelta(hours=2), "p1", 1, attempt_id="t1", criteria_met=["k1"])
    state = replay(s.events, _kb(), NOW)
    assert state.attempt("t1").unverified_reason == "disputed"
    s.add(GradeResolved, T0 + timedelta(hours=3), "p1", 1, attempt_id="t1", resolution="upheld")
    assert replay(s.events, _kb(), NOW).attempt("t1").outcome == "passed"


def test_latest_machine_grade_wins_over_an_older_deterministic_pass() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, met=("k1",), grader="deterministic")
    s.grade("t1", "p1", T0 + timedelta(hours=1), (), ("k1",), grader="model")
    record = replay(s.events, _kb(), NOW).attempt("t1")
    assert record.outcome == "failed"


def test_regrade_after_resolution_that_disagrees_reopens_the_dispute() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, uncertain=True)
    s.add(GradeResolved, T0 + timedelta(hours=1), "p1", 1, attempt_id="t1", resolution="upheld")
    assert replay(s.events, _kb(), NOW).attempt("t1").outcome == "passed"
    s.grade("t1", "p1", T0 + timedelta(hours=2), (), ("k1",))
    assert replay(s.events, _kb(), NOW).attempt("t1").unverified_reason == "disputed"


def test_overturned_failure_drops_its_error_from_the_verified_log() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, met=(), unmet=("k1",))
    s.add(GradeDisputed, T0 + timedelta(hours=1), "p1", 1, attempt_id="t1")
    s.add(GradeResolved, T0 + timedelta(hours=2), "p1", 1, attempt_id="t1",
          resolution="overturned", criteria_met=["k1"])  # fmt: skip
    record = replay(s.events, _kb(), NOW).attempt("t1")
    # the learner's own overturn: shown, never verified evidence
    assert record.outcome == "unverified" and record.unverified_reason == "owner judgement only"
    assert record.named_error is None and record.superseded_errors == ["sign error"]
    assert [c.outcome for c in record.verdict_timeline] == ["unverified", "failed", "unverified"]


# -- B4: equal timestamps ---------------------------------------------------------------------
def test_equal_commit_times_keep_log_order_not_attempt_id_order() -> None:
    s = Stream()
    _passed_then(s)
    same = T0 + DAY + timedelta(minutes=5)
    for attempt, uncertain in (("z", True), ("a", False)):
        s.add(ItemIssued, T0 + DAY, "p2", 1, attempt_id=attempt, mode="review")
        _commit(s, attempt, "p2", same)
        s.grade(attempt, "p2", same + timedelta(minutes=1), ("k1",), uncertain=uncertain)
    state = replay(s.events, _kb(), NOW)
    assert state.attempt("z").fresh and not state.attempt("a").fresh
    assert state.concepts["a"].state == "independent_once"


def test_exposure_logged_just_before_a_commit_at_the_same_time_is_not_fresh() -> None:
    s = Stream()
    _passed_then(s)
    same = T0 + DAY
    s.add(ItemIssued, same - timedelta(minutes=5), "p2", 1, attempt_id="t2", mode="review")
    s.add(HelpOpened, same, "p3", 1, level="solution", before_commit=False, source_item_id="p2")
    _commit(s, "t2", "p2", same)
    s.grade("t2", "p2", same + timedelta(minutes=1), ("k1",))
    state = replay(s.events, _kb(), NOW)
    assert not state.attempt("t2").fresh
    assert state.concepts["a"].state == "independent_once"


def test_dispute_logged_after_a_same_time_resolution_is_kept() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, uncertain=True)
    same = T0 + timedelta(hours=1)
    s.add(GradeResolved, same, "p1", 1, attempt_id="t1", resolution="upheld")
    s.add(GradeDisputed, same, "p1", 1, attempt_id="t1")
    assert replay(s.events, _kb(), NOW).attempt("t1").unverified_reason == "disputed"


# -- I1: criterion identity -------------------------------------------------------------------
def test_criterion_tracks_never_merge_across_ambiguous_ids() -> None:
    kb = knowledge(
        [concept("a"), concept("b")],
        [
            item("x1", ["a"], family="ab/c", criteria=("d",)),
            item("y1", ["b"], family="ab", criteria=("c/d",)),
        ],
    )
    s = Stream()
    s.attempt("t1", "x1", T0, met=("d",))
    s.attempt("t2", "y1", T0 + 2 * DAY, met=("c/d",))
    state = replay(s.events, kb, NOW)
    assert state.criteria["ab/c"]["d"].state == "independent_once"
    assert state.criteria["ab"]["c/d"].state == "independent_once"
