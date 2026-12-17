"""Lesson routes: `GET` serves or starts generation (202 while generating), `regenerate`
(optional body `{request, remember}`: what to explain differently, and whether to keep it).

Both are refused under exam conditions (409 `mock_id`). A failed generation answers 502
with the reason until `regenerate` is called.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.item_wire import AnchorView
from lecturepilot.study_api.learner_brief import NOTE_MAX, remember
from lecturepilot.study_api.lesson_jobs import generate, is_current, mark_generating, read_status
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
    if meta is None or meta.get("status") != "generating":
        mark_generating(store, course_id, concept_id)
    return None


def _start(study: StudyServices, store: StudyStore, course_id: str, concept_id: str) -> None:
    study.lessons.start(
        course_id, concept_id, lambda: generate(study.models, store, course_id, concept_id)
    )


@router.get("", response_model=None)
async def lesson(course_id: str, concept_id: str, store: Store, study: Services):
    async with study.lessons.lock(course_id, concept_id):
        running = study.lessons.running(course_id, concept_id)
        found = await run_in_threadpool(_read, store, course_id, concept_id, running)
        if isinstance(found, LessonView):
            return found
        if found is None:
            _start(study, store, course_id, concept_id)
    return JSONResponse(GENERATING, status_code=202)


class RegenerateBody(BaseModel):
    """What was hard to follow; `remember` also keeps it as a course note for later lessons."""

    model_config = ConfigDict(extra="forbid")

    request: str = Field(default="", max_length=NOTE_MAX)
    remember: bool = False


def _restart(
    store: StudyStore, course_id: str, concept_id: str, body: RegenerateBody, running: bool
) -> None:
    require_no_exam_conditions(store, course_id, "Lessons")
    request = " ".join(body.request.split())
    previous = read_status(store, course_id, concept_id) or {}
    if not request and previous.get("status") == "failed":
        request = str(previous.get("request") or "")  # a retry keeps the learner's wish
    if running:
        if request and request != previous.get("request"):
            raise HTTPException(
                409, "Another lesson rewrite is running. Wait before requesting a different one."
            )
    else:
        mark_generating(store, course_id, concept_id, request)
    if request and body.remember:
        try:
            remember(store, course_id, request, f"lesson:{concept_id}")
        except ValueError:
            pass  # too short to be a note; the rewrite still uses it


@router.post("/regenerate", status_code=202)
async def regenerate(
    course_id: str,
    concept_id: str,
    store: Store,
    study: Services,
    body: RegenerateBody | None = None,
) -> dict:
    async with study.lessons.lock(course_id, concept_id):
        running = study.lessons.running(course_id, concept_id)
        await run_in_threadpool(
            _restart, store, course_id, concept_id, body or RegenerateBody(), running
        )
        if not running:
            _start(study, store, course_id, concept_id)
    return GENERATING
