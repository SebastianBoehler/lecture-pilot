"""Attempts that belong to a mock or worksheet are answered through their set only.

Until the set is submitted or finished, the single-attempt routes (answer, confidence,
reveal, help, tutor) refuse them with 409 and the set id, so nothing reveals a solution in
the middle of an exam or worksheet.
"""

from __future__ import annotations

from lecturepilot.study_api.attempt_meta import AttemptMeta, read_meta
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.mock_store import read_mock
from lecturepilot.study_api.store import StudyStore
from lecturepilot.study_api.worksheet_store import read_worksheet


def open_set(store: StudyStore, course_id: str, meta: AttemptMeta) -> Conflict | None:
    if meta.mock_id is not None:
        mock = read_mock(store.paths(course_id), meta.mock_id)
        if not mock.closed:
            return Conflict(
                "This problem belongs to your open mock exam. Answer it there.",
                mock_id=mock.mock_id,
            )
    if meta.worksheet_id is not None:
        sheet = read_worksheet(store.layout, store.user_id, meta.worksheet_id)
        if not sheet.closed:
            return Conflict(
                "This problem belongs to your open worksheet. Finish the worksheet first.",
                worksheet_id=sheet.worksheet_id,
            )
    return None


def require_released(store: StudyStore, course_id: str, attempt_id: str) -> None:
    conflict = open_set(store, course_id, read_meta(store.paths(course_id), attempt_id))
    if conflict is not None:
        raise conflict
