"""Per-attempt side file: content the event log only references.

Served hint text (so it survives reload), the self-mark skip, the background grade job, the
correction text and model feedback, and paper photos. None of it is evidence: evidence comes
only from events. Updates run under the course lock.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from lecturepilot.study_api.paths import StudyPaths
from lecturepilot.study_api.store import read_json, write_json


class Meta(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ServedHelp(Meta):
    level: str
    content_markdown: str
    source_item_id: str | None = None
    before_commit: bool
    at: str


class GradeJob(Meta):
    status: Literal["pending", "failed"]
    requested_at: str
    error: str | None = None
    job_id: str | None = None  # a result is recorded only for the job that is still current
    images: list[str] = Field(default_factory=list)  # every image this job grades, frozen


class CorrectionRecord(Meta):
    markdown: str
    choice: str | None = None
    success: bool | None  # None: the check itself failed
    feedback_markdown: str
    at: str


class AttemptMeta(Meta):
    shown_steps: str = ""
    help: list[ServedHelp] = Field(default_factory=list)
    self_mark_skipped_at: str | None = None
    self_points: float | None = None
    grade_job: GradeJob | None = None
    correction: CorrectionRecord | None = None
    paper_set: str | None = None  # mock or worksheet id for paper attempts
    mock_id: str | None = None
    worksheet_id: str | None = None
    photos: list[str] = Field(default_factory=list)
    entry_id: str | None = None


def read_meta(paths: StudyPaths, attempt_id: str) -> AttemptMeta:
    data = read_json(paths.attempt_meta(attempt_id))
    if not isinstance(data, dict):
        return AttemptMeta()
    try:
        return AttemptMeta.model_validate(data)
    except ValueError:
        return AttemptMeta()


def write_meta(paths: StudyPaths, attempt_id: str, meta: AttemptMeta) -> None:
    write_json(paths.attempt_meta(attempt_id), meta.model_dump(mode="json"))


def update_meta(paths: StudyPaths, attempt_id: str, change) -> AttemptMeta:
    meta = read_meta(paths, attempt_id)
    change(meta)
    write_meta(paths, attempt_id, meta)
    return meta
