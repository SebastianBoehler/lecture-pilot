"""Disputes and their explicit adjudication (sync; worker threads under the course lock)."""

from __future__ import annotations

from fastapi import HTTPException

from lecturepilot.study.events import GradeDisputed, GradeResolved
from lecturepilot.study_api.attempt_meta import read_meta
from lecturepilot.study_api.attempt_views import grade_view, load
from lecturepilot.study_api.store import StudyStore


def dispute(store: StudyStore, course_id: str, attempt_id: str, reason: str | None) -> None:
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        item = data.item_of(record)
        meta = read_meta(data.paths, attempt_id)
        if record.committed_at is None or not grade_view(data, record, item, meta).dispute_allowed:
            raise HTTPException(409, "There is no grade to dispute now.")
        store.append(
            course_id,
            store.event(
                GradeDisputed, course_id, item, attempt_id=attempt_id, reason=(reason or None)
            ),
        )


def resolve(
    store: StudyStore,
    course_id: str,
    attempt_id: str,
    resolution: str,
    criteria_met: list[str] | None,
) -> None:
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        item = data.item_of(record)
        if resolution == "overturned":
            if criteria_met is None or not set(criteria_met) <= item.private.criterion_ids():
                raise HTTPException(422, "An overturned grade needs criteria_met from the rubric.")
        else:
            criteria_met = None
        if record.unverified_reason not in (
            "disputed",
            "uncertain grade",
            "grade does not match rubric",
        ):
            raise HTTPException(409, "There is nothing to adjudicate on this attempt.")
        store.append(
            course_id,
            store.event(
                GradeResolved,
                course_id,
                item,
                attempt_id=attempt_id,
                resolution=resolution,
                criteria_met=criteria_met,
            ),
        )
