"""Attempt lifecycle routes (`/courses/{course_id}/study/attempts`)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from lecturepilot.study_api import attempt_review as review
from lecturepilot.study_api import attempts as lifecycle
from lecturepilot.study_api.answers import build_answer, image_bytes, parse_flag, read_uploads
from lecturepilot.study_api.attempt_models import AttemptView, CorrectionResult, GradeView, HelpView
from lecturepilot.study_api.attempt_views import attempt_view, load
from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.corrections import correct
from lecturepilot.study_api.canvas_lesson import read_lesson
from lecturepilot.study_api.help import open_help
from lecturepilot.study_api.mock_store import require_no_exam_conditions
from lecturepilot.study_api.plan_entries import resolve_start
from lecturepilot.study_api.set_guard import require_released
from lecturepilot.study_api.set_recovery import recover_owner
from lecturepilot.study_api.store import StudyStore

router = APIRouter(prefix="/courses/{course_id}/study/attempts")
Store = Annotated[StudyStore, Depends(study_store)]
Services = Annotated[StudyServices, Depends(services)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IssueBody(Body):
    item_id: str | None = None
    mode: Literal["placement", "new", "review", "probe", "mixed", "lesson"] | None = None
    entry_id: str | None = None
    lesson_id: str | None = None
    timezone: str | None = Field(default=None, max_length=64)  # as sent to GET /study/today


class HelpBody(Body):
    level: Literal["prompt", "cue", "sibling_worked_example", "worked_step"]


class ConfidenceBody(Body):
    confidence: int = Field(ge=1, le=4)


class SelfMarkBody(Body):
    criteria_met: list[str] | None = None
    skip: bool = False


class DisputeBody(Body):
    reason: str | None = Field(default=None, max_length=500)


class ResolveBody(Body):
    resolution: Literal["upheld", "overturned", "voided"]
    criteria_met: list[str] | None = None


class CorrectionBody(Body):
    markdown: str = Field(max_length=20_000)
    choice: str | None = None


def _view(store: StudyStore, course_id: str, attempt_id: str) -> AttemptView:
    return attempt_view(load(store, course_id), attempt_id)


@router.post("")
def start(course_id: str, body: IssueBody, store: Store, response: Response) -> AttemptView:
    require_no_exam_conditions(store, course_id, "New practice")
    item, mode, variant, entry_id = resolve_start(
        store, course_id, body.item_id, body.mode, body.entry_id, body.timezone
    )
    meta = {"entry_id": entry_id} if entry_id else {}
    if body.lesson_id is not None:
        if mode != "lesson" or body.lesson_id not in item.concept_ids:
            raise HTTPException(422, "The item must belong to the requested lesson.")
        lesson = read_lesson(store, course_id, body.lesson_id)
        target = next((t for t in lesson.targets if t.item_id == item.id), None) if lesson else None
        if target is None:
            raise HTTPException(409, "Lesson changed. Reopen it before starting this check.")
        if target.kind == "faded_worked_example":
            meta["shown_steps"] = target.text
    attempt_id, created = lifecycle.issue(store, course_id, item, mode, variant, **meta)
    response.status_code = 201 if created else 200
    return _view(store, course_id, attempt_id)


@router.get("/{attempt_id}")
async def get(course_id: str, attempt_id: str, store: Store, study: Services) -> AttemptView:
    def read() -> AttemptView:
        return attempt_view(recover_owner(store, course_id, attempt_id), attempt_id)

    view = await run_in_threadpool(read)
    if view.grade is not None and view.grade.status == "pending":
        await study.grades.resume(store, course_id, attempt_id)
    return view


@router.post("/{attempt_id}/help")
async def help_(
    course_id: str, attempt_id: str, body: HelpBody, store: Store, study: Services
) -> HelpView:
    await run_in_threadpool(require_released, store, course_id, attempt_id)
    return await open_help(store, study.models, course_id, attempt_id, body.level)


@router.post("/{attempt_id}/answer")
def answer(
    course_id: str,
    attempt_id: str,
    store: Store,
    idempotency_key: Annotated[str, Form(min_length=1, max_length=200)],
    markdown: Annotated[str, Form()] = "",
    could_not_start: Annotated[str, Form()] = "false",
    choice: Annotated[str | None, Form()] = None,
    numeric: Annotated[str | None, Form()] = None,
    ordering: Annotated[str | None, Form()] = None,
    images: Annotated[list[UploadFile], File(alias="images[]")] = [],
) -> AttemptView:
    require_released(store, course_id, attempt_id)
    uploads = read_uploads(images)
    stored = build_answer(
        markdown=markdown,
        choice=choice,
        numeric=numeric,
        ordering=ordering,
        image_names=[u.name for u in uploads],
        could_not_start=parse_flag(could_not_start),
    )
    lifecycle.commit(store, course_id, attempt_id, stored, uploads)
    return _view(store, course_id, attempt_id)


@router.post("/{attempt_id}/confidence")
def confidence(course_id: str, attempt_id: str, body: ConfidenceBody, store: Store) -> AttemptView:
    require_released(store, course_id, attempt_id)
    lifecycle.rate(store, course_id, attempt_id, body.confidence)
    return _view(store, course_id, attempt_id)


@router.post("/{attempt_id}/reveal")
async def reveal(course_id: str, attempt_id: str, store: Store, study: Services) -> AttemptView:
    await run_in_threadpool(require_released, store, course_id, attempt_id)
    await run_in_threadpool(lifecycle.reveal, store, course_id, attempt_id)
    await study.grades.request(store, course_id, attempt_id)
    return await run_in_threadpool(_view, store, course_id, attempt_id)


@router.post("/{attempt_id}/self-mark")
def self_mark(course_id: str, attempt_id: str, body: SelfMarkBody, store: Store) -> AttemptView:
    if body.skip == (body.criteria_met is not None):
        raise HTTPException(422, "Send either criteria_met or skip: true.")
    lifecycle.self_mark(store, course_id, attempt_id, None if body.skip else body.criteria_met)
    return _view(store, course_id, attempt_id)


@router.get("/{attempt_id}/grade")
async def grade(course_id: str, attempt_id: str, store: Store, study: Services) -> GradeView:
    view = await get(course_id, attempt_id, store, study)
    if view.grade is None:
        raise HTTPException(409, "The grade starts after the reveal.")
    return view.grade


@router.post("/{attempt_id}/regrade")
@router.post("/{attempt_id}/grade")
async def regrade(course_id: str, attempt_id: str, store: Store, study: Services) -> GradeView:
    view = await run_in_threadpool(_view, store, course_id, attempt_id)
    if view.grade is None:
        raise HTTPException(409, "The grade starts after the reveal.")
    if view.grade.status == "done":
        return view.grade
    await study.grades.regrade(store, course_id, attempt_id)
    return (await run_in_threadpool(_view, store, course_id, attempt_id)).grade


@router.post("/{attempt_id}/dispute")
def dispute(course_id: str, attempt_id: str, body: DisputeBody, store: Store) -> GradeView:
    review.dispute(store, course_id, attempt_id, body.reason)
    return _view(store, course_id, attempt_id).grade


@router.post("/{attempt_id}/resolve")
def resolve(course_id: str, attempt_id: str, body: ResolveBody, store: Store) -> GradeView:
    review.resolve(store, course_id, attempt_id, body.resolution, body.criteria_met)
    return _view(store, course_id, attempt_id).grade


@router.post("/{attempt_id}/correction")
async def correction(
    course_id: str, attempt_id: str, body: CorrectionBody, store: Store, study: Services
) -> CorrectionResult:
    return await correct(store, study.models, course_id, attempt_id, body.markdown, body.choice)


@router.get("/{attempt_id}/images/{name}")
def image(course_id: str, attempt_id: str, name: str, store: Store) -> Response:
    paths = store.paths(course_id)
    data, media = image_bytes(paths.answer_dir(attempt_id), name, paths.root)
    return Response(data, media_type=media, headers={"Cache-Control": "private, max-age=86400"})
