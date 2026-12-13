"""Unsealing exposes the reserved paper to practice, lessons and model calls, and that cannot
be undone. It is refused while a sealed mock is started but unfinished or planned today."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException

from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.mock_store import all_mocks
from lecturepilot.study_api.plan_entries import course_plan
from lecturepilot.study_api.store import StudyStore


def require_unseal_allowed(store: StudyStore, course_id: str) -> None:
    for mock in all_mocks(store.paths(course_id), strict=True):
        if mock.kind == "sealed" and not mock.closed:
            raise Conflict(
                "Your sealed mock exam is still open. Finish it before unsealing the paper.",
                mock_id=mock.mock_id,
            )
    plan = course_plan(store, course_id)
    if plan is not None and any(e.kind == "sealed_mock" for e in [*plan.entries, *plan.pending]):
        raise HTTPException(
            409, "The sealed mock exam is planned now. Take it before unsealing the paper."
        )


@contextmanager
def unseal_guard(store: StudyStore, course_id: str) -> Iterator[None]:
    """Hold the course lock while checking and writing an edit that may unseal a paper."""
    with store.lock(course_id):
        require_unseal_allowed(store, course_id)
        yield
