"""Lesson routes: `GET` serves or starts generation (202 while generating), `regenerate`.

Both are refused under exam conditions (409 `mock_id`). A failed generation answers 502
with the reason until `regenerate` is called.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.item_wire import AnchorView
from lecturepilot.study_api.lesson_jobs import is_current, mark_generating, read_status
from lecturepilot.study_api.lesson_models import LessonView
from lecturepilot.study_api.mock_store import require_no_exam_conditions
from lecturepilot.study_api.safe_files import LinkedPath, read_bytes
from lecturepilot.study_api.store import StudyStore

router = APIRouter(prefix="/courses/{course_id}/lessons/{concept_id}")
Store = Annotated[StudyStore, Depends(study_store)]
Services = Annotated[StudyServices, Depends(services)]
GENERATING = {"status": "generating"}


def _read(store: StudyStore, course_id: str, concept_id: str, running: bool):
    """The lesson, or None after marking it for (re)generation."""
    require_no_exam_conditions(store, course_id, "Lessons")
    snapshot = store.require_snapshot(course_id)
    if snapshot.concept(concept_id) is None:
        raise HTTPException(404, "Concept not found.")
    if running:
        return GENERATING
    meta = read_status(store, course_id, concept_id)
    study_paths = store.paths(course_id)
    if meta is not None and meta.get("status") == "failed":
        error = str(meta.get("error") or "failed")
        raise HTTPException(502, {"code": "lesson_failed", "error": error})
    text = None
    if meta is not None and meta.get("status") == "ready":
        try:
            text = read_bytes(study_paths.lesson(concept_id), study_paths.course_root)
        except LinkedPath:
            text = None
    if text is not None and meta is not None:
        if is_current(store, course_id, meta):
            paths = {m.digest: m.path for m in store.materials(course_id).materials}
            return LessonView(
                concept_id=concept_id,
                markdown=text.decode("utf-8"),
                generated_at=datetime.fromisoformat(meta["generated_at"]),
                sources=[
                    AnchorView(**s, path=paths.get(s["material_digest"])) for s in meta["sources"]
                ],
                item_ids=meta["item_ids"],
            )
    mark_generating(store, course_id, concept_id)
    return None


@router.get("", response_model=None)
async def lesson(course_id: str, concept_id: str, store: Store, study: Services):
    running = study.lessons.running(course_id, concept_id)
    found = await run_in_threadpool(_read, store, course_id, concept_id, running)
    if isinstance(found, LessonView):
        return found
    if found is None:
        study.lessons.start(study.models, store, course_id, concept_id)
    return JSONResponse(GENERATING, status_code=202)


def _restart(store: StudyStore, course_id: str, concept_id: str) -> None:
    require_no_exam_conditions(store, course_id, "Lessons")
    mark_generating(store, course_id, concept_id)


@router.post("/regenerate", status_code=202)
async def regenerate(course_id: str, concept_id: str, store: Store, study: Services) -> dict:
    if not study.lessons.running(course_id, concept_id):
        await run_in_threadpool(_restart, store, course_id, concept_id)
        study.lessons.start(study.models, store, course_id, concept_id)
    return GENERATING
