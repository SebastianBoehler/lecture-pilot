"""Credit only what was tested: criteria map to (concept, facet) tracks."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from lecturepilot.study.grading import GRADER_POLICY
from lecturepilot.study.items import Item, RubricCriterion
from lecturepilot.study.replay import replay
from lecturepilot.study_api.concept_views import facet_profile
from study_test_helpers import Stream, concept, item, knowledge

T0 = datetime(2026, 3, 2, 9, 0, tzinfo=UTC)
DAY = timedelta(days=1)
NOW = T0 + 30 * DAY


def crit(cid: str, facet: str, *, concept_id: str | None = None, required: bool = True):
    return RubricCriterion(
        id=cid,
        text=f"criterion {cid}",
        points=1.0,
        facet=facet,
        concept_id=concept_id,
        required=required,
    )


def faceted(iid: str, concepts: list[str], criteria: list[RubricCriterion], **extra) -> Item:
    base = item(iid, concepts, **extra)
    private = base.private.model_copy(update={"criteria": criteria})
    return base.model_copy(update={"private": private})


def bound(it: Item) -> dict:
    return {"criteria_digest": it.private.criteria_digest(), "grader_policy": GRADER_POLICY}


def test_bound_attempt_credits_each_facet_separately() -> None:
    it = faceted("p1", ["a"], [crit("r1", "recall"), crit("a1", "apply")])
    s = Stream()
    s.attempt("t1", "p1", T0, issue=bound(it), outcomes={"r1": "met", "a1": "unmet"})
    state = replay(s.events, knowledge([concept("a")], [it]), NOW)
    assert state.concepts["a"].state == "needs_work"
    facets = state.facets["a"]
    assert facets["recall"].state == "independent_once"
    assert facets["apply"].state == "needs_work"
    assert "unknown" not in facets


def test_legacy_issue_replays_with_facet_unknown() -> None:
    it = faceted("p1", ["a"], [crit("r1", "recall"), crit("a1", "apply")])
    s = Stream()
    s.attempt("t1", "p1", T0, outcomes={"r1": "met", "a1": "met"})  # no grader_policy
    state = replay(s.events, knowledge([concept("a")], [it]), NOW)
    assert set(state.facets["a"]) == {"unknown"}
    assert state.facets["a"]["unknown"].state == "independent_once"
    assert state.concepts["a"].state == "independent_once"


def test_mapped_criterion_credits_only_its_concept() -> None:
    it = faceted(
        "p1",
        ["a", "b"],
        [crit("ka", "apply", concept_id="a"), crit("kb", "explain", concept_id="b")],
    )
    s = Stream()
    s.attempt("t1", "p1", T0, issue=bound(it), outcomes={"ka": "met", "kb": "unmet"})
    state = replay(s.events, knowledge([concept("a"), concept("b")], [it]), NOW)
    assert state.concepts["a"].state == "independent_once"
    assert state.concepts["b"].state == "needs_work"
    assert set(state.facets["a"]) == {"apply"}
    assert set(state.facets["b"]) == {"explain"}


def test_unclear_required_evidence_records_no_observation() -> None:
    it = faceted("p1", ["a"], [crit("r1", "recall"), crit("x1", "explain")])
    s = Stream()
    s.attempt("t1", "p1", T0, issue=bound(it), outcomes={"r1": "met", "x1": "unclear"})
    state = replay(s.events, knowledge([concept("a")], [it]), NOW)
    assert "a" not in state.concepts or not state.concepts["a"].history
    assert state.facets["a"]["recall"].state == "independent_once"
    assert "explain" not in state.facets["a"]


def test_optional_criteria_can_pass_but_never_fail_a_facet() -> None:
    it = faceted("p1", ["a"], [crit("a1", "apply"), crit("x1", "explain", required=False)])
    s = Stream()
    s.attempt("t1", "p1", T0, issue=bound(it), outcomes={"a1": "met", "x1": "unmet"})
    s.attempt("t2", "p1", T0 + DAY, issue=bound(it), outcomes={"a1": "met", "x1": "met"})
    state = replay(s.events, knowledge([concept("a")], [it]), NOW)
    assert state.concepts["a"].history[0].passed
    explain = state.facets["a"]["explain"]
    assert [o.passed for o in explain.history] == [True]


def test_applied_comes_from_the_task_spec_not_the_answer_form() -> None:
    recall_only = faceted("p1", ["a"], [crit("r1", "recall")])  # a free-response recall task
    legacy = item("p2", ["a"])  # no facets: the legacy free-response rule applies
    assert not recall_only.applied and legacy.applied
    s = Stream()
    s.attempt("t1", "p1", T0, issue=bound(recall_only), outcomes={"r1": "met"})
    state = replay(s.events, knowledge([concept("a")], [recall_only, legacy]), NOW)
    assert state.attempts[0].applied is False
    assert state.concepts["a"].history[0].applied is False


def test_observations_keep_their_conditions() -> None:
    it = faceted("p1", ["a"], [crit("a1", "apply")])
    s = Stream()
    s.attempt(
        "t1",
        "p1",
        T0,
        issue=bound(it),
        mode="review",
        help_level="cue",
        outcomes={"a1": "met"},
    )
    state = replay(s.events, knowledge([concept("a")], [it]), NOW)
    observation = state.concepts["a"].history[0]
    assert observation.conditions == ["help:cue", "mode:review"]
    assert observation.assisted


def test_facet_profile_lists_tested_facets_in_a_fixed_order() -> None:
    it = faceted("p1", ["a"], [crit("x1", "transfer"), crit("r1", "recall")])
    legacy = item("p2", ["a"])
    s = Stream()
    s.attempt("t1", "p1", T0, issue=bound(it), outcomes={"x1": "unmet", "r1": "met"})
    s.attempt("t2", "p2", T0 + DAY)
    state = replay(s.events, knowledge([concept("a")], [it, legacy]), NOW)
    profile = [(f.facet, f.state, f.observations) for f in facet_profile(state, "a")]
    assert profile == [
        ("recall", "independent_once", 1),
        ("transfer", "needs_work", 1),
        ("unknown", "independent_once", 1),
    ]
    assert facet_profile(state, "missing") == []


def test_a_pass_that_misses_its_optional_application_is_not_applied_evidence() -> None:
    """Recall met daily on fresh items, the optional application unmet each time: the concept
    has applied tasks, so mastery still waits for a met application criterion."""
    items = [
        faceted(f"p{n}", ["a"], [crit(f"r{n}", "recall"), crit(f"x{n}", "apply", required=False)])
        for n in range(3)
    ]
    s = Stream()
    for n, it in enumerate(items):
        outcomes = {f"r{n}": "met", f"x{n}": "unmet"}
        s.attempt(f"t{n}", it.id, T0 + n * DAY, issue=bound(it), outcomes=outcomes)
    state = replay(s.events, knowledge([concept("a")], items), NOW)
    assert state.concepts["a"].state == "independent_once"
    s.attempt("t3", "p0", T0 + 3 * DAY, issue=bound(items[0]), outcomes={"r0": "met"})
    applied = faceted("q", ["a"], [crit("r9", "recall"), crit("x9", "apply", required=False)])
    s.attempt("t4", "q", T0 + 4 * DAY, issue=bound(applied), outcomes={"r9": "met", "x9": "met"})
    state = replay(s.events, knowledge([concept("a")], [*items, applied]), NOW)
    assert state.concepts["a"].state == "demonstrated_after_delay"
