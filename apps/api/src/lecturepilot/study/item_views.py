"""The learner-facing payload of an issued attempt, built for its mode and variant.

This is the one place that decides whether an item may be shown: sealed items only inside a
sealed mock. New attempts are issued on active items only (`issuable`, checked at issue); an
attempt that already holds an item keeps rendering it after the owner withdraws (flags) it. Review, mixed, worksheet and mock attempts never carry concept
or family ids or source anchors (they can name the method), and an MCQ issued without its
choices carries none. Resumed attempts must rebuild the view from the recorded mode and
variant (`AttemptRecord.mode`, `AttemptRecord.variant`), never from a UI flag.
"""

from __future__ import annotations

from lecturepilot.study.events import IssueMode, IssueVariant
from lecturepilot.study.items import (
    Anchor,
    Item,
    ItemForm,
    ItemSubpart,
    McqChoice,
    SealedItemError,
)
from lecturepilot.study.records import StrictRecord

METHOD_HIDDEN_MODES = frozenset({"review", "mixed", "worksheet", "mock", "sealed_mock"})


class IssuedItemView(StrictRecord):
    attempt_id: str
    item_id: str
    revision: int
    mode: IssueMode
    variant: IssueVariant
    form: ItemForm
    points: float | None
    est_minutes: int
    stem: str
    subparts: list[ItemSubpart]
    choices: list[McqChoice]
    concept_ids: list[str]
    anchors: list[Anchor]


def issuable(item: Item, mode: str) -> bool:
    if item.status == "sealed":
        return mode == "sealed_mock"
    return item.status == "active" and mode != "sealed_mock"


def issue_view(
    item: Item, *, attempt_id: str, mode: IssueMode, variant: IssueVariant = "standard"
) -> IssuedItemView:
    if item.status == "sealed" and mode != "sealed_mock":
        raise SealedItemError(f"item {item.id} is sealed until the sealed mock")
    if variant == "without_choices" and item.form != "mcq":
        raise ValueError("only MCQ items can be issued without choices")
    view = item.public_view(sealed_mock=mode == "sealed_mock")
    hidden = mode in METHOD_HIDDEN_MODES
    return IssuedItemView(
        attempt_id=attempt_id,
        item_id=view.id,
        revision=view.revision,
        mode=mode,
        variant=variant,
        form=view.form,
        points=view.points,
        est_minutes=view.est_minutes,
        stem=view.stem,
        subparts=view.subparts,
        choices=[] if variant == "without_choices" else view.choices,
        concept_ids=[] if hidden else view.concept_ids,
        anchors=[] if hidden else view.anchors,
    )
