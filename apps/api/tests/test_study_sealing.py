"""Sealed-material boundary and issued-item payloads (review B5, I13, nit 3)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import ValidationError

from lecturepilot.study.item_views import issue_view
from lecturepilot.study.items import Anchor, McqChoice, SealedItemError
from lecturepilot.study.knowledge import Material
from lecturepilot.study.replay import replay
from study_test_helpers import T0, Stream, concept, item, knowledge

SEALED_STEM = "SEALED-STEM-7f3a"


def _material(name: str, *, sealed: bool, role: str = "past_exam", **extra) -> Material:
    fields = dict(
        path=f"{name}.pdf",
        digest=f"digest-{name}",
        kind="pdf",
        role=role,
        role_source="owner",
        sealed=sealed,
        page_count=2,
        pages_extracted=2,
        status="ready",
    )
    return Material(**(fields | extra))


def _anchored(iid: str, digest: str, status: str = "active", **extra):
    return item(
        iid, ["a"], anchors=[Anchor(material_digest=digest, page=1)], status=status, **extra
    )


def test_ready_material_must_cover_every_page() -> None:
    with pytest.raises(ValidationError, match="every page"):
        _material("p", sealed=False, page_count=1, pages_extracted=0)


def test_active_item_anchored_to_a_sealed_paper_is_rejected() -> None:
    with pytest.raises(ValidationError, match="anchored to a sealed paper"):
        knowledge(
            [concept("a")],
            [_anchored("x", "digest-exam")],
            materials=[_material("exam", sealed=True)],
        )


def test_concept_anchored_to_a_sealed_paper_is_rejected() -> None:
    with pytest.raises(ValidationError, match="concept a"):
        knowledge(
            [concept("a", anchors=[Anchor(material_digest="digest-exam", page=1)])],
            [],
            materials=[_material("exam", sealed=True)],
        )


def test_paired_solution_is_sealed_with_its_paper() -> None:
    exam = _material("exam", sealed=True)
    solution = _material("sol", sealed=False, role="past_exam_solution", pairs_with="exam.pdf")
    with pytest.raises(ValidationError, match="sealed together"):
        knowledge([concept("a")], [], materials=[exam, solution])
    sealed_solution = solution.model_copy(update={"sealed": True})
    knowledge([concept("a")], [], materials=[exam, sealed_solution])


def _sealed_kb():
    sealed = _anchored("s1", "digest-exam", status="sealed")
    sealed = sealed.model_copy(update={"stem": SEALED_STEM})
    return knowledge(
        [concept("a")],
        [sealed, item("p1", ["a"], family="fa")],
        materials=[_material("exam", sealed=True)],
    )


def test_sealed_stem_only_leaves_through_a_sealed_mock_view() -> None:
    sealed = _sealed_kb().item("s1")
    with pytest.raises(SealedItemError):
        sealed.public_view()
    for mode in ("new", "review", "mixed", "placement"):
        with pytest.raises(SealedItemError):
            issue_view(sealed, attempt_id="t", mode=mode)
    view = issue_view(sealed, attempt_id="t", mode="sealed_mock")
    dumped = view.model_dump_json()
    assert SEALED_STEM in dumped
    assert "SECRET" not in dumped and "digest-exam" not in dumped


def test_sealed_item_attempted_outside_the_sealed_mock_earns_nothing() -> None:
    s = Stream()
    s.attempt("t1", "s1", T0)
    s.attempt("t2", "s1", T0 + timedelta(days=2), mode="sealed_mock")
    state = replay(s.events, _sealed_kb(), T0 + timedelta(days=5))
    assert state.attempt("t1").unverified_reason == "sealed item outside the sealed mock"
    assert state.attempt("t2").outcome == "passed"


def _mcq():
    choices = [McqChoice(id="x", text="CHOICE-X"), McqChoice(id="y", text="CHOICE-Y")]
    return item(
        "m1",
        ["chain-rule"],
        family="chain-rule-family",
        form="mcq",
        choices=choices,
        anchors=[Anchor(material_digest="digest-slides", page=4)],
        private={"mcq_key": "x"},
    )


def test_review_view_hides_the_method_and_without_choices_hides_choices() -> None:
    review = issue_view(_mcq(), attempt_id="t", mode="review", variant="without_choices")
    dumped = review.model_dump_json()
    for leak in ("CHOICE-X", "chain-rule", "digest-slides", "SECRET"):
        assert leak not in dumped
    learn = issue_view(_mcq(), attempt_id="t", mode="new")
    assert [c.id for c in learn.choices] == ["x", "y"] and learn.concept_ids == ["chain-rule"]
    with pytest.raises(ValueError, match="only MCQ"):
        issue_view(item("q", ["a"]), attempt_id="t", mode="review", variant="without_choices")


def test_without_choices_variant_survives_reload_and_rejects_deterministic_grading() -> None:
    from lecturepilot.study.events import ItemIssued
    from lecturepilot.study.planner import plan
    from lecturepilot.study.plan_models import CoursePlanInput, StudyBudget
    from study_test_helpers import course

    kb = knowledge([concept("chain-rule")], [_mcq()])
    s = Stream()
    s.add(ItemIssued, T0, "m1", 1, attempt_id="t1", mode="review", variant="without_choices")
    now = T0 + timedelta(hours=1)
    state = replay(s.events, kb, now)
    assert state.attempt("t1").variant == "without_choices"
    crs = course(None)
    budget = StudyBudget(default_minutes=60, timezone="UTC")
    data = CoursePlanInput(course=crs, knowledge=kb, state=state)
    resume = plan([data], now, budget).course(crs.id).entries[0]
    assert (resume.kind, resume.variant) == ("resume", "without_choices")

    s = Stream()
    s.attempt("t2", "m1", T0, mode="review", grader="deterministic")
    s.events[0] = s.events[0].model_copy(update={"variant": "without_choices"})
    record = replay(s.events, kb, now).attempt("t2")
    assert record.unverified_reason == "grade does not match rubric"
