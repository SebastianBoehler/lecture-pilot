"""`ItemView`: the only shape in which an item reaches the browser.

Built from `item_views.issue_view` (mode and variant decide visibility). Anchors are filtered
to open, non-solution materials and carry the file path for in-app navigation. Ordering items
never expose their subparts (labels and authored order give the answer away); an attempt
gets `ordering_steps` shuffled under opaque, attempt-bound ids instead.
"""

from __future__ import annotations

import hashlib
from typing import Literal

from pydantic import BaseModel, ConfigDict

from lecturepilot.study.ingest.records import MaterialsFile
from lecturepilot.study.ingest.visibility import PRIVATE_ROLES
from lecturepilot.study.item_views import METHOD_HIDDEN_MODES, issue_view
from lecturepilot.study.items import Anchor, Item, ItemSubpart, McqChoice


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AnchorView(Wire):
    material_digest: str
    page: int
    page_end: int | None = None
    path: str | None = None


class StepView(Wire):
    id: str
    text: str


class ItemView(Wire):
    id: str
    revision: int
    family_id: str | None
    concept_ids: list[str]
    form: str
    origin: str
    points: float | None
    est_minutes: int
    stem: str
    subparts: list[ItemSubpart]
    choices: list[McqChoice]
    anchors: list[AnchorView]
    variant: Literal["standard", "without_choices"] = "standard"
    ordering_steps: list[StepView] | None = None
    final_answer: Literal["number", "expression"] | None = None
    asks_working: bool = False


def has_steps(item: Item) -> bool:
    """An ordering item with unique step labels and a private order that permutes them."""
    labels = [s.label for s in item.subparts]
    order = item.private.step_order
    return (
        item.form == "ordering"
        and len(labels) >= 2
        and len(set(labels)) == len(labels)
        and order is not None
        and sorted(order) == sorted(labels)
    )


def step_id(attempt_id: str, label: str) -> str:
    return "s" + hashlib.sha256(f"{attempt_id}\0{label}".encode()).hexdigest()[:12]


def canonical_steps(item: Item, attempt_id: str) -> list[str]:
    """The private correct order (from the solution, never the printed order) as this
    attempt's step ids."""
    return [step_id(attempt_id, label) for label in item.private.step_order or []]


def printed_steps(item: Item, attempt_id: str) -> list[tuple[int, str, str, str]]:
    """(printed number, step id, label, text) in this attempt's shuffled order."""
    by_id = {step_id(attempt_id, s.label): s for s in item.subparts}
    order = sorted(by_id)
    return [(n, sid, by_id[sid].label, by_id[sid].stem) for n, sid in enumerate(order, 1)]


def shuffled_steps(item: Item, attempt_id: str) -> list[StepView]:
    steps = [StepView(id=step_id(attempt_id, s.label), text=s.stem) for s in item.subparts]
    return sorted(steps, key=lambda s: s.id)  # deterministic per attempt, unrelated to order


def public_anchors(anchors: list[Anchor], materials: MaterialsFile) -> list[AnchorView]:
    by_digest = {}
    for material in materials.materials:
        by_digest.setdefault(material.digest, []).append(material)
    out = []
    for anchor in anchors:
        owners = by_digest.get(anchor.material_digest, [])
        if not owners or any(m.sealed or m.role in PRIVATE_ROLES for m in owners):
            continue
        out.append(
            AnchorView(
                material_digest=anchor.material_digest,
                page=anchor.page,
                page_end=anchor.page_end,
                path=owners[0].path,
            )
        )
    return out


def attempt_item_view(
    item: Item,
    attempt_id: str,
    mode: str,
    variant: str,
    materials: MaterialsFile,
    *,
    show_sources: bool,
) -> ItemView:
    """Source pages point at the answer: callers pass `show_sources` only after the reveal."""
    view = issue_view(item, attempt_id=attempt_id, mode=mode, variant=variant)
    steps = shuffled_steps(item, attempt_id) if has_steps(item) else None
    return ItemView(
        id=item.id,
        revision=item.revision,
        family_id=None if mode in METHOD_HIDDEN_MODES else item.family_id,
        concept_ids=view.concept_ids,
        form=view.form,
        origin=item.origin,
        points=view.points,
        est_minutes=view.est_minutes,
        stem=view.stem,
        subparts=[] if item.form == "ordering" else view.subparts,
        choices=view.choices,
        anchors=public_anchors(view.anchors, materials) if show_sources else [],
        variant=view.variant,
        ordering_steps=steps,
        final_answer=item.final_answer,
        asks_working=item.asks_working,
    )


def bank_item_view(item: Item, materials: MaterialsFile) -> ItemView:
    """An item outside an attempt (item bank, worked example): never sealed, no ordering."""
    view = item.public_view()
    return ItemView(
        id=view.id,
        revision=view.revision,
        family_id=view.family_id,
        concept_ids=view.concept_ids,
        form=view.form,
        origin=view.origin,
        points=view.points,
        est_minutes=view.est_minutes,
        stem=view.stem,
        subparts=[] if item.form == "ordering" else view.subparts,
        choices=view.choices,
        anchors=public_anchors(view.anchors, materials),
        final_answer=view.final_answer,
        asks_working=view.asks_working,
    )


def max_points(item: Item) -> float:
    return float(sum(c.points for c in item.private.criteria))
