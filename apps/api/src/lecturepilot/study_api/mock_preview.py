"""Size a mock before starting it (no record, no attempts, no item data, no unsealing), and
the reserved paper's state for the exam launcher."""

from __future__ import annotations

from typing import Literal

from fastapi import HTTPException

from lecturepilot.study_api.mock_select import sealed_papers
from lecturepilot.study_api.mock_store import MockRecord, all_mocks
from lecturepilot.study_api.mocks import select
from lecturepilot.study_api.set_models import CreateMock, MockPreview
from lecturepilot.study_api.store import StudyStore, now

ReservedPaper = Literal["none", "available", "open", "used"]


def preview(store: StudyStore, course_id: str, body: CreateMock) -> MockPreview:
    with store.lock(course_id):
        mocks = all_mocks(store.paths(course_id), strict=True)
        current = next((m for m in mocks if not m.closed), None)
        if current is not None:  # creating would return the open mock
            return MockPreview(
                question_count=len(current.item_ids),
                estimated_minutes=current.minutes,
                minutes=current.minutes,
                needs_confirmation=False,
                open_mock_id=current.mock_id,
            )
        items, minutes, _, _, unconfirmed = select(store, course_id, body, mocks, now())
    if not items:
        raise HTTPException(409, "No problems are available for a mock exam yet.")
    return MockPreview(
        question_count=len(items),
        estimated_minutes=sum(i.est_minutes for i in items),
        minutes=minutes,
        needs_confirmation=unconfirmed,
        open_mock_id=None,
    )


def reserved_paper(store: StudyStore, course_id: str, mocks: list[MockRecord]) -> ReservedPaper:
    snapshot = store.snapshot(course_id)
    papers = sealed_papers(snapshot) if snapshot is not None else {}
    if not papers:
        return "none"
    sealed = [m for m in mocks if m.kind == "sealed"]
    if any(not m.closed for m in sealed):
        return "open"
    written = {m.paper for m in sealed}
    return "available" if any(path not in written for path in papers) else "used"
