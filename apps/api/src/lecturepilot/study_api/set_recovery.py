"""Complete the set an attempt belongs to before the attempt is shown (sync; worker thread).

A crash between a set's closing intent and its final write leaves revealed attempts in a set
that still reads as open; reading one of them finishes the close first, so no single attempt
shows its solution while its set is half closed.
"""

from __future__ import annotations

from lecturepilot.study.workflow import in_set
from lecturepilot.study_api import mocks, worksheets
from lecturepilot.study_api.attempt_meta import read_meta
from lecturepilot.study_api.attempt_views import load
from lecturepilot.study_api.set_guard import set_ids
from lecturepilot.study_api.store import StudyStore


def recover_owner(store: StudyStore, course_id: str, attempt_id: str) -> None:
    data = load(store, course_id)
    record = data.record(attempt_id)
    meta = read_meta(data.paths, attempt_id)
    if not in_set(record) and meta.mock_id is None and meta.worksheet_id is None:
        return
    mock_id, worksheet_id = set_ids(record, meta)
    if mock_id is not None:
        mocks.recover(store, course_id, mock_id)
    if worksheet_id is not None:
        worksheets.recover(store, worksheet_id)
