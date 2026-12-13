"""Attempts that belong to a mock or worksheet are answered through their set only.

Until the set is submitted or finished, the single-attempt routes (answer, confidence,
reveal, help, tutor) refuse them with 409 and the set id, so nothing reveals a solution in
the middle of an exam or worksheet. Set membership comes from the attempt's issue event; the
side file only fills in for attempts issued before the event carried it. Any disagreement,
a missing set record or a set that does not list the attempt fails closed (409).
"""

from __future__ import annotations

from fastapi import HTTPException

from lecturepilot.study.learner_state import AttemptRecord
from lecturepilot.study.workflow import SET_MODES
from lecturepilot.study_api.attempt_meta import AttemptMeta, read_meta
from lecturepilot.study_api.attempt_views import load
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.mock_store import read_mock
from lecturepilot.study_api.store import StudyStore
from lecturepilot.study_api.worksheet_store import read_worksheet

DAMAGED = "This problem's mock or worksheet record is damaged; it stays locked until repaired."


def set_ids(record: AttemptRecord, meta: AttemptMeta) -> tuple[str | None, str | None]:
    event = (record.mock_id, record.worksheet_id)
    side = (meta.mock_id, meta.worksheet_id)
    if event == (None, None):
        if record.mode in SET_MODES and side == (None, None):
            raise Conflict(DAMAGED, attempt_id=record.attempt_id)
        return side
    if side != (None, None) and side != event:
        raise Conflict(DAMAGED, attempt_id=record.attempt_id)
    return event


def set_of(store: StudyStore, course_id: str, record: AttemptRecord) -> str | None:
    mock_id, worksheet_id = set_ids(record, read_meta(store.paths(course_id), record.attempt_id))
    return mock_id or worksheet_id


def open_set(
    store: StudyStore, course_id: str, record: AttemptRecord, meta: AttemptMeta | None = None
) -> Conflict | None:
    meta = meta if meta is not None else read_meta(store.paths(course_id), record.attempt_id)
    mock_id, worksheet_id = set_ids(record, meta)
    try:
        if mock_id is not None:
            mock = read_mock(store.paths(course_id), mock_id)
            if mock.attempts.get(record.item_id) != record.attempt_id:
                return Conflict(DAMAGED, mock_id=mock_id)
            if not mock.closed:
                return Conflict(
                    "This problem belongs to your open mock exam. Answer it there.",
                    mock_id=mock.mock_id,
                )
        if worksheet_id is not None:
            sheet = read_worksheet(store.layout, store.user_id, worksheet_id)
            if sheet.attempts.get(record.item_id) != record.attempt_id:
                return Conflict(DAMAGED, worksheet_id=worksheet_id)
            if not sheet.closed:
                return Conflict(
                    "This problem belongs to your open worksheet. Finish the worksheet first.",
                    worksheet_id=sheet.worksheet_id,
                )
    except (HTTPException, ValueError) as error:
        if isinstance(error, Conflict):
            raise
        return Conflict(DAMAGED, attempt_id=record.attempt_id)
    return None


def require_released(store: StudyStore, course_id: str, attempt_id: str) -> None:
    record = load(store, course_id).record(attempt_id)
    conflict = open_set(store, course_id, record)
    if conflict is not None:
        raise conflict
