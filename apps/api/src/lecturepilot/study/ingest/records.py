"""Persisted ingestion records: page manifests, coverage, seal state, overrides and status.

These live next to the knowledge snapshot. None of them carries item stems, references,
criteria or page text, so they are safe to return from status endpoints.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from lecturepilot.study.knowledge import Material, MaterialRole

NonNegativeInt = Annotated[int, Field(ge=0)]
ShortText = Annotated[str, Field(max_length=200)]


class IngestRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PageManifest(IngestRecord):
    """Full per-page extraction of one uploaded file, stored under `pages/<digest>/`."""

    extractor_version: str
    path: str
    digest: str
    kind: str
    page_count: NonNegativeInt
    pages_extracted: NonNegativeInt
    images: bool  # every extracted page has a rendered PNG
    status: Literal["ready", "failed"]
    error: str | None = None
    warnings: list[str] = Field(default_factory=list)

    @property
    def complete(self) -> bool:
        return self.status == "ready" and self.pages_extracted == self.page_count


class PageCoverage(IngestRecord):
    page: Annotated[int, Field(ge=1)]
    item_ids: list[str] = Field(default_factory=list)
    no_item_reason: ShortText | None = None


class FileCoverage(IngestRecord):
    """Every page of an extracted file maps to item ids or an explicit no-item reason."""

    step: Literal["items", "solutions", "concepts"]
    pages: list[PageCoverage] = Field(default_factory=list)
    pages_total: NonNegativeInt = 0

    @property
    def complete(self) -> bool:
        covered = {p.page for p in self.pages if p.item_ids or p.no_item_reason}
        return covered == set(range(1, self.pages_total + 1))


class SealState(IngestRecord):
    decision: Literal["none", "auto", "owner", "pending"]
    sealed_paths: list[str] = Field(default_factory=list)
    reason: str = ""

    @property
    def seal_decision_pending(self) -> bool:
        return self.decision == "pending"


class MaterialsFile(IngestRecord):
    schema_version: Literal[1] = 1
    materials: list[Material] = Field(default_factory=list)
    seal: SealState = Field(default_factory=lambda: SealState(decision="none"))
    coverage: dict[str, list[FileCoverage]] = Field(default_factory=dict)


class RoleOverride(IngestRecord):
    role: MaterialRole
    pairs_with: str | None = None


class Overrides(IngestRecord):
    """Owner decisions. Each is a later write that wins over model output."""

    schema_version: Literal[1] = 1
    roles: dict[str, RoleOverride] = Field(default_factory=dict)
    seals: dict[str, bool] = Field(default_factory=dict)
    item_flags: dict[str, ShortText] = Field(default_factory=dict)
    concept_titles: dict[str, ShortText] = Field(default_factory=dict)
    concept_merges: dict[str, str] = Field(default_factory=dict)
    concepts_not_examined: dict[str, bool] = Field(default_factory=dict)


StepState = Literal["pending", "running", "done", "failed", "skipped"]


class StepStatus(IngestRecord):
    state: StepState = "pending"
    calls: NonNegativeInt = 0
    cached: NonNegativeInt = 0
    input_tokens: NonNegativeInt = 0
    output_tokens: NonNegativeInt = 0
    tokens_unknown: NonNegativeInt = 0
    errors: list[ShortText] = Field(default_factory=list)


class FileStatus(IngestRecord):
    path: str
    digest: str
    kind: str
    steps: dict[str, StepState] = Field(default_factory=dict)
    page_count: NonNegativeInt = 0
    pages_extracted: NonNegativeInt = 0
    duplicate_of: str | None = None
    error: str | None = None


class IngestStatus(IngestRecord):
    course_id: str
    state: Literal["idle", "running", "succeeded", "failed"] = "idle"
    job_id: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    revision: str | None = None
    stale: bool = False  # owner changes need another run to take full effect
    steps: dict[str, StepStatus] = Field(default_factory=dict)
    files: dict[str, FileStatus] = Field(default_factory=dict)
    seal_decision_pending: bool = False
