"""Worksheet records: today's planned problems of one course, printed for paper practice.

One open worksheet per course and plan date: creating another returns it. Worksheets never
gate anything (they are practice, not exam conditions), but their attempts are answered
only through the worksheet (`finish`), never one at a time.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.study_api.paths import worksheet_path
from lecturepilot.study_api.store import read_json, write_json


class WorksheetRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    worksheet_id: str
    course_id: str
    plan_date: date
    timezone: str
    created_at: datetime
    item_ids: list[str]
    attempts: dict[str, str]  # item id -> attempt id
    entry_ids: list[str] = Field(default_factory=list)
    worked_example_ids: list[str] = Field(default_factory=list)  # printed, studied first
    variants: dict[str, str] = Field(default_factory=dict)  # item id -> issued variant
    issuing: bool = False  # created; some reserved attempts may not be issued yet
    closing_at: datetime | None = None  # finish began: ratings frozen
    closing_confidence: dict[str, int] = Field(default_factory=dict)
    finished_at: datetime | None = None
    solutions_opened_before: datetime | None = None
    solutions_opened_after: datetime | None = None

    @property
    def closed(self) -> bool:
        return self.finished_at is not None


def _dir(layout: StorageLayout, user_id: str) -> Path:
    return worksheet_path(layout, user_id, "w0").parent


def read_worksheet(layout: StorageLayout, user_id: str, worksheet_id: str) -> WorksheetRecord:
    data = read_json(worksheet_path(layout, user_id, worksheet_id))
    if not isinstance(data, dict):
        raise HTTPException(404, "Worksheet not found.")
    return WorksheetRecord.model_validate(data)


def write_worksheet(layout: StorageLayout, user_id: str, record: WorksheetRecord) -> None:
    path = worksheet_path(layout, user_id, record.worksheet_id)
    write_json(path, record.model_dump(mode="json"))


def all_worksheets(layout: StorageLayout, user_id: str) -> list[WorksheetRecord]:
    directory = _dir(layout, user_id)
    if not directory.is_dir():
        return []
    records = []
    for path in sorted(directory.glob("w*.json")):
        data = read_json(path)
        if isinstance(data, dict):
            try:
                records.append(WorksheetRecord.model_validate(data))
            except ValueError:
                continue
    return sorted(records, key=lambda r: r.created_at, reverse=True)
