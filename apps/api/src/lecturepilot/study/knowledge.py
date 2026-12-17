"""Course, material, concept graph and the versioned knowledge snapshot replay/plan read."""

from __future__ import annotations

from datetime import date, time
from functools import cached_property
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from lecturepilot.study.items import (
    Anchor,
    Item,
    ItemPrivate,
    ItemPublicView,
    ItemSubpart,
    McqChoice,
    RubricCriterion,
)
from lecturepilot.study.records import NonEmpty, StrictRecord, unique

__all__ = [
    "Anchor",
    "Concept",
    "Course",
    "Item",
    "ItemPrivate",
    "ItemPublicView",
    "ItemSubpart",
    "KnowledgeSnapshot",
    "Material",
    "McqChoice",
    "RubricCriterion",
]

MaterialRole = Literal[
    "slides",
    "script",
    "notes",
    "exercise_sheet",
    "solution",
    "past_exam",
    "past_exam_solution",
    "formula_sheet",
    "other",
]
NonNegativeInt = Annotated[int, Field(ge=0)]


def _check_timezone(name: str | None) -> str | None:
    if name is None:
        return None
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError(f"unknown IANA timezone: {name}") from error
    return name


class Course(StrictRecord):
    id: NonEmpty
    title: NonEmpty
    language: NonEmpty
    exam_date: date | None = None
    exam_time: time | None = None
    daily_minutes: NonNegativeInt | None = None
    exam_notes: str = ""
    timezone: str | None = None  # overrides the global settings timezone when set

    _tz = field_validator("timezone")(_check_timezone)


class Material(StrictRecord):
    path: NonEmpty
    digest: NonEmpty
    kind: NonEmpty
    role: MaterialRole
    role_source: Literal["model", "owner"]
    pairs_with: str | None = None
    sealed: bool
    page_count: NonNegativeInt
    pages_extracted: NonNegativeInt
    status: Literal["pending", "extracting", "ready", "failed"]
    error: str | None = None

    @model_validator(mode="after")
    def _pages(self) -> Material:
        if self.pages_extracted > self.page_count:
            raise ValueError("pages_extracted cannot exceed page_count")
        if self.status == "failed" and not self.error:
            raise ValueError("failed materials must record an error")
        if self.status == "ready" and self.pages_extracted != self.page_count:
            raise ValueError("a ready material must have every page extracted")
        return self


class Concept(StrictRecord):
    id: NonEmpty
    title: NonEmpty
    summary: str
    kind: Literal["fact", "concept", "procedure", "problem_type"]
    anchors: list[Anchor] = Field(default_factory=list)
    prerequisites: list[NonEmpty] = Field(default_factory=list)
    confusable_with: list[NonEmpty] = Field(default_factory=list)
    exam_weight: Annotated[float, Field(ge=0)]
    weight_basis: Literal["past_exam_points", "exercise_frequency", "source_emphasis", "unknown"]
    owner_flags: list[str] = Field(default_factory=list)


class KnowledgeSnapshot(StrictRecord):
    """One revision of a course's knowledge. `item_history` keeps superseded item revisions so
    evidence stays bound to the revision that was actually attempted."""

    course_id: NonEmpty
    revision: NonEmpty
    materials: list[Material] = Field(default_factory=list)
    concepts: list[Concept]
    items: list[Item]
    item_history: list[Item] = Field(default_factory=list)

    @model_validator(mode="after")
    def _graph(self) -> KnowledgeSnapshot:
        ids = [c.id for c in self.concepts]
        unique(ids, "concept id")
        unique([i.id for i in self.items], "item id")
        unique([f"{i.id}@{i.revision}" for i in [*self.items, *self.item_history]], "revision")
        known = set(ids)
        for c in self.concepts:
            for ref in [*c.prerequisites, *c.confusable_with]:
                if ref not in known or ref == c.id:
                    raise ValueError(f"concept {c.id} references unknown concept {ref}")
        for i in [*self.items, *self.item_history]:
            missing = [cid for cid in i.concept_ids if cid not in known]
            if missing:
                raise ValueError(f"item {i.id} references unknown concept {missing[0]}")
        _reject_cycles({c.id: list(c.prerequisites) for c in self.concepts})
        _check_sealing(self)
        return self

    def concept(self, concept_id: str) -> Concept | None:
        return next((c for c in self.concepts if c.id == concept_id), None)

    def item(self, item_id: str) -> Item | None:
        return next((i for i in self.items if i.id == item_id), None)

    @cached_property
    def _revisions(self) -> dict[tuple[str, int], Item]:
        return {(i.id, i.revision): i for group in (self.items, self.item_history) for i in group}

    def model_copy(self, *, update=None, deep=False) -> KnowledgeSnapshot:
        copy = super().model_copy(update=update, deep=deep)
        copy.__dict__.pop("_revisions", None)
        return copy

    def item_revision(self, item_id: str, revision: int) -> Item | None:
        return self._revisions.get((item_id, revision))

    def confusable(self, concept_id: str) -> frozenset[str]:
        """Symmetric closure of `confusable_with` for one concept."""
        direct = (
            set(self.concept(concept_id).confusable_with) if self.concept(concept_id) else set()
        )
        reverse = {c.id for c in self.concepts if concept_id in c.confusable_with}
        return frozenset(direct | reverse)


def _check_sealing(snapshot: KnowledgeSnapshot) -> None:
    """Sealing covers a paper, its paired solution, every item anchored to either and no
    teaching concept: anything derived from a sealed paper is itself sealed."""
    by_ref = {m.digest: m for m in snapshot.materials} | {m.path: m for m in snapshot.materials}
    for material in snapshot.materials:
        partner = by_ref.get(material.pairs_with or "")
        if partner is not None and partner.sealed != material.sealed:
            raise ValueError(f"material {material.path} and its pair must be sealed together")
    sealed = {m.digest for m in snapshot.materials if m.sealed}
    for current in snapshot.items:
        if current.status != "sealed" and any(a.material_digest in sealed for a in current.anchors):
            raise ValueError(f"item {current.id} is anchored to a sealed paper but not sealed")
    for c in snapshot.concepts:
        if any(a.material_digest in sealed for a in c.anchors):
            raise ValueError(f"concept {c.id} is anchored to a sealed paper")


def _reject_cycles(edges: dict[str, list[str]]) -> None:
    state: dict[str, int] = {}

    def visit(node: str, path: list[str]) -> None:
        mark = state.get(node, 0)
        if mark == 1:
            raise ValueError(f"prerequisite cycle: {' -> '.join([*path, node])}")
        if mark == 2:
            return
        state[node] = 1
        for nxt in sorted(edges.get(node, [])):
            visit(nxt, [*path, node])
        state[node] = 2

    for node in sorted(edges):
        visit(node, [])
