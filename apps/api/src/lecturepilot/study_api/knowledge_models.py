"""Wire models of the knowledge routes (docs/study-api.md, "Knowledge and ingestion")."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import ConfigDict, Field

from lecturepilot.study_api.item_wire import ItemView, Wire

IngestState = Literal["idle", "running", "interrupted", "done", "partial", "failed"]


class StepView(Wire):
    name: str
    state: str  # pending | running | done | failed | skipped
    done: int  # model calls made plus calls answered from the artifact cache
    total: int | None = None  # known once the step finished
    calls: int
    cached: int
    error: str | None = None


class MaterialView(Wire):
    path: str
    kind: str
    role: str | None
    role_source: Literal["model", "owner"] | None
    pairs_with: str | None
    sealed: bool
    seal_decision_pending: bool
    page_count: int
    pages_extracted: int
    status: Literal["pending", "extracting", "ready", "failed"]
    error: str | None = None
    duplicate_of: str | None = None


class Counts(Wire):
    concepts: int
    items_authentic: int
    items_generated: int
    items_hidden: int  # sealed, flagged-out or quarantined: not practised


class IngestionView(Wire):
    state: IngestState
    job_id: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    revision: str | None = None
    stale: bool  # owner edits wait for the next run to take full effect
    seal_decision_pending: bool
    seal_reason: str | None = None
    steps: list[StepView]
    files: list[MaterialView]
    counts: Counts
    cost_usd_estimate: float | None
    warnings: list[str]


class MaterialPatch(Wire):
    role: (
        Literal[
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
        | None
    ) = None
    pairs_with: str | None = None
    sealed: bool | None = None


class ConceptCounts(Wire):
    attempts: int
    unaided_passes: int
    failures: int
    self_graded_passes: int  # unverified self-marked successes, shown apart


class FacetEvidence(Wire):
    """Evidence for one kind of thinking on a concept, from criteria mapped to that facet.
    `unknown` collects legacy attempts graded before criteria carried facets."""

    facet: Literal["recall", "explain", "apply", "transfer", "discriminate", "unknown"]
    state: str
    delayed_passes: int  # one-sleep mastery steps done in the current epoch (2 = demonstrated)
    observations: int


class OwnerFlags(Wire):
    not_examined: bool = False
    # The learner's call on how likely it is examined; scales the plan's weight.
    relevance: Literal["core", "normal", "unlikely", "skip"] = "normal"


class ConceptView(Wire):
    id: str
    title: str
    summary: str
    kind: str
    exam_weight: float  # share of the course's exam weight, 0..1
    raw_exam_weight: float
    weight_basis: str
    evidence_state: str
    delayed_passes: int  # one-sleep mastery steps done in the current epoch (2 = demonstrated)
    facets: list[FacetEvidence]  # facets with evidence, in a fixed facet order
    counts: ConceptCounts
    last_attempt_at: str | None = None
    next_due_at: date | None = None
    item_count: int
    has_lesson: bool
    owner_flags: OwnerFlags
    prerequisites: list[str]
    confusable_with: list[str]
    area_id: str | None = None  # null until subject areas exist


class EdgeView(Wire):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: str = Field(alias="from")
    to: str
    kind: Literal["prerequisite", "confusable"]  # prerequisite: `from` comes before `to`


class ConceptsView(Wire):
    concepts: list[ConceptView]
    edges: list[EdgeView]


class ConceptPatch(Wire):
    title: str | None = None
    not_examined: bool | None = None
    area_id: str | None = None


class MergeBody(Wire):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    into: str
    from_: list[str] = Field(alias="from", min_length=1, max_length=50)


class BankItem(Wire):
    item: ItemView
    status: Literal["active", "flagged", "quarantined"]
    origin: str
    form: str
    est_minutes: int
    evidence_state: str
    reserved: bool  # the family's last unseen item: practising it spends its delayed check


class ItemsView(Wire):
    items: list[BankItem]


class FlagBody(Wire):
    reason: str = Field(min_length=1, max_length=500)
