"""Deterministic item assembly from drafts, criteria, tags and generated gap items."""

from __future__ import annotations

from pydantic import ValidationError

from lecturepilot.study.ingest.criteria import task_points
from lecturepilot.study.ingest.gap_checks import APPLIED
from lecturepilot.study.ingest.join import Draft, parse_number
from lecturepilot.study.ingest.notation import check_texts
from lecturepilot.study.ingest.rubric import answer_unit, final_expression, is_keyed, rubric
from lecturepilot.study.items import (
    Anchor,
    Item,
    ItemPrivate,
    ItemSubpart,
    McqChoice,
)


def authentic_item(
    draft: Draft, criteria: dict | None, concept_ids: list[str], status: str
) -> Item | str:
    """The item, or a content-free reason why it cannot be built."""
    if criteria is None:
        return "criteria missing"
    if not concept_ids:
        return "not tagged to a concept"
    task = draft.task
    form, stem, choices = task["form"], task["stem"].strip(), task["choices"]
    key = draft.mcq_key if draft.mcq_key in {c["id"] for c in choices} else None
    if form == "mcq" and key is None:
        stem = "\n".join([stem, *(f"({c['id']}) {c['text']}" for c in choices)])
        form, choices = "free_response", []
    if form == "numeric" and draft.numeric_answer is None:
        form = "free_response"
    order = _step_order(draft)
    if form == "ordering" and order is None:
        form = "free_response"  # no unique steps or no stated order: answered in writing
    expression = None if form in ("mcq", "ordering") else final_expression(draft.answer_expression)
    subparts = [
        ItemSubpart(
            label=s["label"].strip() or "?", stem=s["stem"].strip() or "?", points=s["points"]
        )
        for s in task["subparts"]
    ]
    try:
        item = Item(
            id=draft.id,
            revision=1,
            family_id=draft.family_id,
            concept_ids=concept_ids,
            form=form,
            origin=draft.origin,
            difficulty_hint=task["difficulty_hint"],
            points=task_points(draft),
            est_minutes=max(1, int(task["est_minutes"])),
            stem=stem or f"Task {draft.label}",
            subparts=subparts,
            choices=[McqChoice(id=c["id"], text=c["text"]) for c in choices],
            anchors=[_anchor(draft.digest, task["start_page"], task["end_page"])],
            private=ItemPrivate(
                reference=draft.reference,
                criteria=rubric(
                    criteria["criteria"], form, concept_ids, is_keyed(form, expression)
                ),
                criteria_source="reference" if draft.reference else "generated",
                mcq_key=key if form == "mcq" else None,
                numeric_answer=draft.numeric_answer if form == "numeric" else None,
                step_order=order if form == "ordering" else None,
                answer_expression=expression,
                answer_unit=answer_unit(draft.answer_unit) if form == "numeric" else None,
            ),
            status=status,
        )
    except ValidationError as exc:
        return f"invalid item ({exc.error_count()} validation errors)"
    return _publishable(item)


def _step_order(draft: Draft) -> list[str] | None:
    """The solution's order of the task's step labels, when it is a permutation of unique,
    non-empty printed labels (the printed order is never taken as the answer)."""
    labels = [s["label"].strip() for s in draft.task["subparts"]]
    order = [label.strip() for label in draft.step_order or []]
    if len(labels) < 2 or not all(labels) or len(set(labels)) != len(labels):
        return None
    return order if sorted(order) == sorted(labels) else None


def generated_item(
    item_id: str, concept_id: str, item: dict, anchors: dict[str, list]
) -> Item | str:
    choices = [McqChoice(id=c["id"], text=c["text"]) for c in item["choices"]]
    explanations = None
    if item["form"] == "mcq" and len(item["option_explanations"]) == len(choices):
        explanations = {c.id: text for c, text in zip(choices, item["option_explanations"])}
    try:
        built = Item(
            id=item_id,
            revision=1,
            family_id="fam-" + item_id.removeprefix("it-"),
            concept_ids=[concept_id],
            form=item["form"],
            origin="generated",
            difficulty_hint=item["difficulty_hint"],
            points=item["points"],
            est_minutes=item["est_minutes"],
            stem=item["stem"],
            choices=choices,
            anchors=[_anchor(*anchors[ref], anchors[ref][1]) for ref in item["excerpt_ids"]],
            private=ItemPrivate(
                reference=item["reference"],
                criteria=rubric(
                    item["criteria"], item["form"], [concept_id], is_keyed(item["form"], None)
                ),
                criteria_source="generated",
                mcq_key=item["mcq_key"] if item["form"] == "mcq" else None,
                option_explanations=explanations,
                numeric_answer=parse_number(item["numeric_answer"])
                if item["form"] == "numeric"
                else None,
            ),
        )
    except (ValidationError, KeyError) as exc:
        return f"invalid generated item ({type(exc).__name__})"
    return _publishable(built)


def _publishable(item: Item) -> Item | str:
    """Garbled math (a saved result no model could redo) is never published."""
    try:
        check_texts(item.model_dump(mode="json", include=ATTEMPTED))
    except ValueError:
        return "garbled notation"
    return item


def is_applied(item: Item) -> bool:
    return item.form in APPLIED or item.origin == "past_exam"


ATTEMPTED = {"form", "stem", "subparts", "choices", "points", "private"}


def with_revision(item: Item, previous: Item | None) -> tuple[Item, Item | None]:
    """Bump the revision only when what a learner attempts changed (stem, choices, points or
    private reference/criteria). Tags, family, anchors and status are metadata: they update in
    place so existing evidence stays bound to its revision."""
    if previous is None:
        return item, None
    if _attempted(item) == _attempted(previous):
        return item.model_copy(update={"revision": previous.revision}), None
    return item.model_copy(update={"revision": previous.revision + 1}), previous


def _attempted(item: Item) -> dict:
    """What a learner attempts; the criterion-to-concept mapping is metadata like tags."""
    data = item.model_dump(mode="json", include=ATTEMPTED)
    for criterion in data["private"]["criteria"]:
        criterion.pop("concept_id", None)
    return data


def _anchor(digest: str, start: int, end: int) -> Anchor:
    return Anchor(material_digest=digest, page=start, page_end=end if end > start else None)
