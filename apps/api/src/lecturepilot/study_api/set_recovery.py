"""Recover interrupted sets and their grades when displaying a set or a single attempt.

A crash between a set's closing intent and its final write leaves revealed attempts in a set
that still reads as open; reading one of them finishes the close first, so no single attempt
shows its solution while its set is half closed.
"""

from __future__ import annotations

from collections.abc import Callable

from fastapi.concurrency import run_in_threadpool

from lecturepilot.study.workflow import in_set
from lecturepilot.study_api import mocks, worksheets
from lecturepilot.study_api.attempt_meta import read_meta
from lecturepilot.study_api.attempt_views import CourseData, load
from lecturepilot.study_api.grade_jobs import GradeJobs
from lecturepilot.study_api.set_guard import set_ids
from lecturepilot.study_api.set_models import SetView
from lecturepilot.study_api.store import StudyStore


def recover_owner(store: StudyStore, course_id: str, attempt_id: str) -> CourseData:
    data = load(store, course_id)
    record = data.record(attempt_id)
    meta = read_meta(data.paths, attempt_id)
    if not in_set(record) and meta.mock_id is None and meta.worksheet_id is None:
        return data
    mock_id, worksheet_id = set_ids(record, meta)
    if mock_id is not None:
        closed = mocks.recover(store, course_id, mock_id).closed
    elif worksheet_id is not None:
        closed = worksheets.recover(store, worksheet_id).closed
    else:
        return data
    # Recovery can commit and reveal a previously unfinished set.
    return load(store, course_id) if closed and not record.revealed else data


async def poll_set(store: StudyStore, grades: GradeJobs, render: Callable[[], SetView]) -> SetView:
    """The view already reports every grade. Recheck under lock and render again only
    if a missing or interrupted job might need work."""
    view = await run_in_threadpool(render)
    due = []
    for attempt in view.results or ():
        if attempt.grade is None or attempt.grade.status not in ("none", "pending"):
            continue
        if attempt.paper and (not attempt.answer or not attempt.answer.images):
            continue
        if not grades.running(store, view.course_id, attempt.attempt_id):
            due.append(attempt.attempt_id)
    if not due:
        return view
    await grades.reconcile(store, view.course_id, due)
    return await run_in_threadpool(render)
