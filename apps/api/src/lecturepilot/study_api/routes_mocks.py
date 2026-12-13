"""Mock exam routes (`/courses/{course_id}/study/mocks`)."""

from __future__ import annotations

import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool

from lecturepilot.study_api import mocks
from lecturepilot.study_api.mock_preview import preview, reserved_paper
from lecturepilot.study_api.answers import build_answer, image_bytes, parse_flag, read_uploads
from lecturepilot.study_api.attempt_models import AnswerView, AttemptView
from lecturepilot.study_api.attempt_views import attempt_view, load
from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.mock_store import MockRecord, all_mocks, write_mock
from lecturepilot.study_api.paper_render import build_sheet, sheet_response
from lecturepilot.study_api.set_flow import add_photos, log_solutions, self_grade
from lecturepilot.study_api.set_models import (
    CreateMock,
    FinishBody,
    MockList,
    MockPreview,
    SelfGradeBody,
    SetView,
)
from lecturepilot.study_api.set_views import draft_view, mock_summary, mock_view
from lecturepilot.study_api.store import StudyStore, now

router = APIRouter(prefix="/courses/{course_id}/study/mocks")
Store = Annotated[StudyStore, Depends(study_store)]
Services = Annotated[StudyServices, Depends(services)]
Format = Annotated[Literal["pdf", "html"], Query(alias="format")]


async def _reconcile(study: StudyServices, store: StudyStore, record: MockRecord) -> None:
    """Schedule every closed attempt's missing or interrupted grade (after a restart too)."""
    if record.closed:
        await study.grades.reconcile(store, record.course_id, list(record.attempts.values()))


async def _settled(store: StudyStore, study: StudyServices, course_id: str, mock_id: str):
    record = await run_in_threadpool(mocks.recover, store, course_id, mock_id)
    await _reconcile(study, store, record)
    return record


def _all(store: StudyStore, course_id: str) -> list[MockRecord]:
    return [mocks.recover(store, course_id, r.mock_id) for r in all_mocks(store.paths(course_id))]


@router.post("")
def create(course_id: str, body: CreateMock, store: Store, response: Response) -> SetView:
    record, created = mocks.create(store, course_id, body)
    response.status_code = 201 if created else 200
    return mock_view(store, record)


@router.post("/preview")
def preview_mock(course_id: str, body: CreateMock, store: Store) -> MockPreview:
    return preview(store, course_id, body)


@router.get("")
async def list_mocks(course_id: str, store: Store, study: Services) -> MockList:
    settled = await run_in_threadpool(_all, store, course_id)
    for record in settled:
        await _reconcile(study, store, record)
    settled.sort(key=lambda r: (r.closed, -r.created_at.timestamp()))
    reserved = await run_in_threadpool(reserved_paper, store, course_id, settled)
    return MockList(mocks=[mock_summary(r) for r in settled], now=now(), reserved_paper=reserved)


@router.get("/{mock_id}")
async def get(course_id: str, mock_id: str, store: Store, study: Services) -> SetView:
    record = await _settled(store, study, course_id, mock_id)
    return await run_in_threadpool(mock_view, store, record)


@router.post("/{mock_id}/start")
def start(course_id: str, mock_id: str, store: Store) -> SetView:
    return mock_view(store, mocks.start(store, course_id, mock_id))


@router.put("/{mock_id}/answers/{item_id}")
def autosave(
    course_id: str,
    mock_id: str,
    item_id: str,
    store: Store,
    markdown: Annotated[str, Form()] = "",
    could_not_start: Annotated[str, Form()] = "false",
    choice: Annotated[str | None, Form()] = None,
    numeric: Annotated[str | None, Form()] = None,
    ordering: Annotated[str | None, Form()] = None,
    keep_images: Annotated[str, Form()] = "[]",
    idempotency_key: Annotated[str | None, Form(max_length=200)] = None,
    images: Annotated[list[UploadFile], File(alias="images[]")] = [],
) -> AnswerView:
    try:
        keep = json.loads(keep_images)
    except ValueError as error:
        raise HTTPException(422, "keep_images must be a JSON array of image URLs.") from error
    if not isinstance(keep, list) or not all(isinstance(k, str) for k in keep):
        raise HTTPException(422, "keep_images must be a JSON array of image URLs.")
    draft = build_answer(
        markdown=markdown,
        choice=choice,
        numeric=numeric,
        ordering=ordering,
        image_names=[],
        could_not_start=parse_flag(could_not_start),
    )
    uploads = read_uploads(images)
    saved = mocks.save_draft(
        store, course_id, mock_id, item_id, draft, keep, uploads, key=idempotency_key
    )
    return draft_view(course_id, mock_id, saved)


@router.post("/{mock_id}/submit")
async def submit(
    course_id: str, mock_id: str, store: Store, study: Services, body: FinishBody | None = None
) -> SetView:
    confidence = body.confidence if body else {}
    record = await run_in_threadpool(mocks.close, store, course_id, mock_id, confidence, "browser")
    await _reconcile(study, store, record)
    return await run_in_threadpool(mock_view, store, record)


@router.post("/{mock_id}/finish")
def finish(course_id: str, mock_id: str, store: Store, body: FinishBody | None = None) -> SetView:
    record = mocks.close(store, course_id, mock_id, body.confidence if body else {}, "paper")
    return mock_view(store, record)


@router.post("/{mock_id}/items/{item_id}/self-grade")
def grade_self(
    course_id: str, mock_id: str, item_id: str, body: SelfGradeBody, store: Store
) -> AttemptView:
    record = mocks.recover(store, course_id, mock_id)
    attempt_id = self_grade(store, course_id, record, item_id, body.criteria_met, body.points)
    return attempt_view(load(store, course_id), attempt_id)


@router.post("/{mock_id}/items/{item_id}/photo")
async def photo(
    course_id: str,
    mock_id: str,
    item_id: str,
    store: Store,
    study: Services,
    images: Annotated[list[UploadFile], File(alias="images[]")] = [],
) -> AttemptView:
    uploads = await run_in_threadpool(read_uploads, images)
    record = await run_in_threadpool(mocks.recover, store, course_id, mock_id)
    if record.delivery != "paper":
        raise HTTPException(409, "Photos are for paper mocks; browser answers are graded already.")
    attempt_id = await run_in_threadpool(add_photos, store, course_id, record, item_id, uploads)
    await study.grades.request(store, course_id, attempt_id)
    return await run_in_threadpool(lambda: attempt_view(load(store, course_id), attempt_id))


def _sheet(store: StudyStore, course_id: str, mock_id: str, solutions: bool, fmt: str):
    with store.lock(course_id):
        record = mocks.recover(store, course_id, mock_id)
        if solutions:
            if log_solutions(store, course_id, record):
                write_mock(store.paths(course_id), record)
    title = "Sealed past paper" if record.kind == "sealed" else "Mock exam"
    sheet = build_sheet(
        store, course_id, mock_id, record.item_ids, record.attempts,
        title=title, minutes=record.minutes if record.timed else None,
    )  # fmt: skip
    return sheet_response(store, course_id, mock_id, sheet, solutions=solutions, fmt=fmt)


@router.get("/{mock_id}/pdf")
def questions(course_id: str, mock_id: str, store: Store, fmt: Format = "pdf") -> Response:
    return _sheet(store, course_id, mock_id, False, fmt)


@router.get("/{mock_id}/solutions/pdf")
def solutions(course_id: str, mock_id: str, store: Store, fmt: Format = "pdf") -> Response:
    return _sheet(store, course_id, mock_id, True, fmt)


@router.get("/{mock_id}/images/{name}")
def image(course_id: str, mock_id: str, name: str, store: Store) -> Response:
    paths = store.paths(course_id)
    mocks.recover(store, course_id, mock_id)
    data, media = image_bytes(paths.mock_images(mock_id), name, paths.root)
    return Response(data, media_type=media, headers={"Cache-Control": "private, max-age=86400"})
