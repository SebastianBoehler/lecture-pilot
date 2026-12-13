"""Mock exam routes (`/courses/{course_id}/study/mocks`)."""

from __future__ import annotations

import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool

from lecturepilot.study_api import mocks
from lecturepilot.study_api.answers import build_answer, image_bytes, parse_flag, read_uploads
from lecturepilot.study_api.attempt_models import AnswerView, AttemptView
from lecturepilot.study_api.attempt_views import attempt_view, load
from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.mock_store import MockRecord, all_mocks, read_mock, write_mock
from lecturepilot.study_api.paper_render import build_sheet, sheet_response
from lecturepilot.study_api.set_flow import add_photos, log_solutions, self_grade
from lecturepilot.study_api.set_models import (
    CreateMock,
    FinishBody,
    MockList,
    SelfGradeBody,
    SetView,
)
from lecturepilot.study_api.set_views import draft_view, mock_summary, mock_view
from lecturepilot.study_api.store import StudyStore, now

router = APIRouter(prefix="/courses/{course_id}/study/mocks")
Store = Annotated[StudyStore, Depends(study_store)]
Services = Annotated[StudyServices, Depends(services)]
Format = Annotated[Literal["pdf", "html"], Query(alias="format")]


async def _grade_all(study: StudyServices, store: StudyStore, course_id: str, record: MockRecord):
    for attempt_id in record.attempts.values():
        await study.grades.request(store, course_id, attempt_id)


async def _settled(store: StudyStore, study: StudyServices, course_id: str, mock_id: str):
    record = await run_in_threadpool(read_mock, store.paths(course_id), mock_id)
    record, submitted = await run_in_threadpool(mocks.settle, store, course_id, record)
    if submitted:
        await _grade_all(study, store, course_id, record)
    return record


@router.post("")
def create(course_id: str, body: CreateMock, store: Store, response: Response) -> SetView:
    record, created = mocks.create(store, course_id, body)
    response.status_code = 201 if created else 200
    return mock_view(store, record)


@router.get("")
async def list_mocks(course_id: str, store: Store, study: Services) -> MockList:
    records = await run_in_threadpool(all_mocks, store.paths(course_id))
    settled = [await _settled(store, study, course_id, r.mock_id) for r in records]
    settled.sort(key=lambda r: (r.closed, -r.created_at.timestamp()))
    return MockList(mocks=[mock_summary(r) for r in settled], now=now())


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
    saved = mocks.save_draft(store, course_id, mock_id, item_id, draft, keep, read_uploads(images))
    return draft_view(course_id, mock_id, saved)


@router.post("/{mock_id}/submit")
async def submit(
    course_id: str, mock_id: str, store: Store, study: Services, body: FinishBody | None = None
) -> SetView:
    confidence = body.confidence if body else {}
    record = await run_in_threadpool(mocks.submit, store, course_id, mock_id, confidence)
    await _grade_all(study, store, course_id, record)
    return await run_in_threadpool(mock_view, store, record)


@router.post("/{mock_id}/finish")
def finish(course_id: str, mock_id: str, store: Store, body: FinishBody | None = None) -> SetView:
    record = mocks.finish(store, course_id, mock_id, body.confidence if body else {})
    return mock_view(store, record)


@router.post("/{mock_id}/items/{item_id}/self-grade")
def grade_self(
    course_id: str, mock_id: str, item_id: str, body: SelfGradeBody, store: Store
) -> AttemptView:
    record = read_mock(store.paths(course_id), mock_id)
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
    record = await run_in_threadpool(read_mock, store.paths(course_id), mock_id)
    if record.delivery != "paper":
        raise HTTPException(409, "Photos are for paper mocks; browser answers are graded already.")
    attempt_id = await run_in_threadpool(add_photos, store, course_id, record, item_id, uploads)
    await study.grades.request(store, course_id, attempt_id)
    return await run_in_threadpool(lambda: attempt_view(load(store, course_id), attempt_id))


def _sheet(store: StudyStore, course_id: str, mock_id: str, solutions: bool, fmt: str):
    with store.lock(course_id):
        record = read_mock(store.paths(course_id), mock_id)
        if solutions:
            if record.delivery == "browser" and not record.closed:
                raise HTTPException(409, "Solutions open after you submit the mock.")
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
    read_mock(store.paths(course_id), mock_id)
    data, media = image_bytes(store.paths(course_id).mock_images(mock_id), name)
    return Response(data, media_type=media, headers={"Cache-Control": "private, max-age=86400"})
