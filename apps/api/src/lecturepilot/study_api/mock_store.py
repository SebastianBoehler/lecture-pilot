"""Mock records (`mocks/<mid>.json`) and the exam-conditions gate.

A mock issues all its attempts at creation. Browser mocks start at once and keep autosaved
drafts here (images stored once under `mocks/<mid>/images/`, referenced by URL) until submit
commits them; paper mocks are committed by `finish`, and a timed paper mock's clock starts
with an explicit `start` so printing does not eat exam time.

Exam conditions hold while a timed or sealed mock is open (not finished or submitted) and
not past its deadline plus a grace period: the tutor, lessons, new practice and pre-commit
help for that course are refused.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from lecturepilot.study_api.answers import StoredAnswer
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.paths import StudyPaths
from lecturepilot.study_api.store import StudyStore, now, read_json, write_json

GRACE = timedelta(minutes=2)


class MockRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mock_id: str
    course_id: str
    kind: Literal["mock", "sealed"]
    delivery: Literal["browser", "paper"]
    timed: bool
    minutes: int
    created_at: datetime
    started_at: datetime | None = None  # timed paper: set by `start`
    ends_at: datetime | None = None
    item_ids: list[str]
    attempts: dict[str, str]  # item id -> attempt id
    drafts: dict[str, StoredAnswer] = Field(default_factory=dict)
    finished_at: datetime | None = None  # paper: the learner put the pen down
    submitted_at: datetime | None = None  # browser: answers committed
    solutions_opened_before: datetime | None = None
    solutions_opened_after: datetime | None = None
    concept_ids: list[str] = Field(default_factory=list)
    selection_note: str = ""
    paper: str | None = None  # sealed mocks: the sealed paper's path

    @property
    def closed(self) -> bool:
        return self.submitted_at is not None or self.finished_at is not None

    def expired(self, at: datetime | None = None) -> bool:
        return self.ends_at is not None and (at or now()) > self.ends_at + GRACE

    @property
    def state(self) -> str:
        if self.submitted_at is not None:
            return "submitted"
        if self.finished_at is not None:
            return "finished"
        return "ready" if self.started_at is None else "open"

    def gating(self, at: datetime | None = None) -> bool:
        """Exam conditions hold: open, timed or sealed, and not past the deadline."""
        return not self.closed and (self.timed or self.kind == "sealed") and not self.expired(at)

    def exam_conditions_until(self) -> datetime | None:
        """When the gate lifts by itself (None: only finish or submit lift it)."""
        return self.ends_at + GRACE if self.ends_at is not None and self.gating() else None


def read_mock(paths: StudyPaths, mock_id: str) -> MockRecord:
    data = read_json(paths.mock(mock_id))
    if not isinstance(data, dict):
        raise HTTPException(404, "Mock not found.")
    return MockRecord.model_validate(data)


def write_mock(paths: StudyPaths, record: MockRecord) -> None:
    write_json(paths.mock(record.mock_id), record.model_dump(mode="json"))


def all_mocks(paths: StudyPaths) -> list[MockRecord]:
    if not paths.mocks_dir.is_dir():
        return []
    records = []
    for path in sorted(paths.mocks_dir.glob("m*.json")):
        data = read_json(path)
        if isinstance(data, dict):
            try:
                records.append(MockRecord.model_validate(data))
            except ValueError:
                continue
    return sorted(records, key=lambda r: r.created_at, reverse=True)


def gating_mock(store: StudyStore, course_id: str) -> MockRecord | None:
    return next((m for m in all_mocks(store.paths(course_id)) if m.gating()), None)


def require_no_exam_conditions(store: StudyStore, course_id: str, what: str) -> None:
    mock = gating_mock(store, course_id)
    if mock is not None:
        raise ExamConditions(mock.mock_id, what)


class ExamConditions(Conflict):
    def __init__(self, mock_id: str, what: str) -> None:
        detail = f"{what} is paused while your mock exam is running. Submit it first."
        super().__init__(detail, mock_id=mock_id)
