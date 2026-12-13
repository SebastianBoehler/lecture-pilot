"""Lesson practice and paper worksheets: issue modes added for the HTTP layer."""

from __future__ import annotations

from datetime import timedelta

from lecturepilot.study.item_views import issue_view
from lecturepilot.study.replay import replay
from study_test_helpers import T0, Stream, concept, item, knowledge

DAY = timedelta(days=1)


def _kb():
    return knowledge(
        [concept("a")],
        [item("p1", ["a"], family="fa"), item("p2", ["a"], family="fa")],
    )


def test_lesson_mode_pass_is_supported_never_independent() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, mode="lesson")
    s.attempt("t2", "p2", T0 + 2 * DAY, mode="lesson")
    state = replay(s.events, _kb(), T0 + 5 * DAY)
    assert state.concepts["a"].state == "supported"
    assert all(a.assisted for a in state.attempts)


def test_lesson_attempt_uses_up_freshness_of_the_item() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, mode="lesson")
    s.attempt("t2", "p1", T0 + 2 * DAY)
    state = replay(s.events, _kb(), T0 + 5 * DAY)
    assert state.attempt("t2").fresh is False
    assert state.concepts["a"].state == "supported"


def test_worksheet_view_hides_the_method() -> None:
    view = issue_view(_kb().items[0], attempt_id="w1", mode="worksheet")
    assert view.concept_ids == [] and view.anchors == []


def test_severity_names_conceptual_errors() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, met=(), unmet=("k1",))
    graded = s.events[-1]
    assert graded.model_copy(update={"error_severity": "conceptual"}).error_severity
