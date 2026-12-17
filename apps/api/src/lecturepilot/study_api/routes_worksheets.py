"""Worksheet routes: `POST /study/today/worksheet` and `/study/worksheets/{worksheet_id}`."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool

from lecturepilot.study.workflow import review_pending
from lecturepilot.study_api import worksheets
from lecturepilot.study_api.answers import image_bytes, read_uploads
from lecturepilot.study_api.attempt_models import AnswerView, AttemptView
from lecturepilot.study_api.attempt_views import CourseData, attempt_view, load
from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.paper_render import build_sheet, sheet_response
from lecturepilot.study_api.set_draft_form import DraftForm, draft_form
from lecturepilot.study_api.set_flow import add_photos, log_solutions, self_grade
from lecturepilot.study_api.set_models import (
    CreateWorksheet,
    FinishBody,
    SelfGradeBody,
    SetView,
    WorksheetList,
    WorksheetSummary,
)
from lecturepilot.study_api.set_recovery import poll_set
from lecturepilot.study_api.set_views import draft_view, worksheet_images_url, worksheet_view
from lecturepilot.study_api.store import StudyStore
from lecturepilot.study_api.worksheet_store import (
    WorksheetRecord,
    all_worksheets,
    read_worksheet,
    write_worksheet,
)

router = APIRouter()
Store = Annotated[StudyStore, Depends(study_store)]
Services = Annotated[StudyServices, Depends(services)]
Format = Annotated[Literal["pdf", "html"], Query(alias="format")]
BASE = "/study/worksheets/{worksheet_id}"


def _read(store: StudyStore, worksheet_id: str) -> WorksheetRecord:
    record = read_worksheet(store.layout, store.user_id, worksheet_id)
    store.course(record.course_id)  # 404 once the course is gone
    return worksheets.recover(store, worksheet_id)


def _awaiting_review(data: CourseData, record: WorksheetRecord) -> bool:
    attempts = [data.record(a) for a in record.attempts.values()]
    return any(review_pending(a, data.item_or_none(a)) for a in attempts)


@router.post("/study/today/worksheet")
def create(body: CreateWorksheet, store: Store, response: Response) -> SetView:
    record, created = worksheets.create(store, body)
    response.status_code = 201 if created else 200
    return worksheet_view(store, record)


@router.get("/study/worksheets")
async def list_worksheets(
    store: Store, study: Services, status: Literal["open", "awaiting_review", "all"] = "open"
) -> WorksheetList:
    """`open`: not finished; `awaiting_review`: finished with an item not yet self-graded or
    with a correction due; `all`: every worksheet. Each row carries its status."""

    def rows() -> list[tuple[WorksheetRecord, str]]:
        known = set(store.course_ids())
        found = []
        courses: dict[str, CourseData] = {}
        for sheet in all_worksheets(store.layout, store.user_id):
            if sheet.course_id not in known or (status == "open" and sheet.closed):
                continue
            record = sheet if sheet.closed else worksheets.recover(store, sheet.worksheet_id)
            state = "open"
            if record.closed:
                if status == "open":
                    continue
                if record.course_id not in courses or not sheet.closed:
                    courses[record.course_id] = load(store, record.course_id)
                pending = _awaiting_review(courses[record.course_id], record)
                state = "awaiting_review" if pending else "done"
            if status in ("all", state):
                found.append((record, state))
        return found

    found = await run_in_threadpool(rows)
    attempts: dict[str, list[str]] = {}
    for record, state in found:
        if state != "open":
            attempts.setdefault(record.course_id, []).extend(record.attempts.values())
    for course_id, ids in attempts.items():
        await study.grades.reconcile(store, course_id, ids)
    return WorksheetList(
        worksheets=[
            WorksheetSummary(
                worksheet_id=r.worksheet_id,
                course_id=r.course_id,
                plan_date=r.plan_date,
                created_at=r.created_at,
                finished_at=r.finished_at,
                items=len(r.item_ids),
                status=state,
            )
            for r, state in found
        ]
    )


@router.get(BASE)
async def get(worksheet_id: str, store: Store, study: Services) -> SetView:
    record = await run_in_threadpool(_read, store, worksheet_id)
    return await poll_set(store, study.grades, lambda: worksheet_view(store, record))


@router.post(BASE + "/finish")
def finish(worksheet_id: str, store: Store, body: FinishBody | None = None) -> SetView:
    _read(store, worksheet_id)
    record = worksheets.finish(store, worksheet_id, body.confidence if body else {})
    return worksheet_view(store, record)


@router.put(BASE + "/answers/{item_id}")
def autosave(
    worksheet_id: str,
    item_id: str,
    store: Store,
    form: Annotated[DraftForm, Depends(draft_form)],
) -> AnswerView:
    _read(store, worksheet_id)
    saved = worksheets.save_draft(
        store, worksheet_id, item_id, form.draft, form.keep, form.uploads, key=form.key
    )
    return draft_view(worksheet_images_url(worksheet_id), saved)


@router.post(BASE + "/submit")
async def submit(
    worksheet_id: str, store: Store, study: Services, body: FinishBody | None = None
) -> SetView:
    confidence = body.confidence if body else {}
    await run_in_threadpool(_read, store, worksheet_id)
    record = await run_in_threadpool(worksheets.finish, store, worksheet_id, confidence, "browser")
    await study.grades.reconcile(store, record.course_id, list(record.attempts.values()))
    return await run_in_threadpool(worksheet_view, store, record)


@router.get(BASE + "/images/{name}")
def image(worksheet_id: str, name: str, store: Store) -> Response:
    record = _read(store, worksheet_id)
    paths = store.paths(record.course_id)
    data, media = image_bytes(paths.worksheet_images(worksheet_id), name, paths.root)
    return Response(data, media_type=media, headers={"Cache-Control": "private, max-age=86400"})


@router.post(BASE + "/items/{item_id}/self-grade")
def grade_self(worksheet_id: str, item_id: str, body: SelfGradeBody, store: Store) -> AttemptView:
    record = _read(store, worksheet_id)
    attempt_id = self_grade(
        store, record.course_id, record, item_id, body.criteria_met, body.points
    )
    return attempt_view(load(store, record.course_id), attempt_id)


@router.post(BASE + "/items/{item_id}/photo")
async def photo(
    worksheet_id: str,
    item_id: str,
    store: Store,
    study: Services,
    images: Annotated[list[UploadFile], File(alias="images[]")] = [],
) -> AttemptView:
    record = await run_in_threadpool(_read, store, worksheet_id)
    if record.delivery != "paper":
        raise HTTPException(409, "Photos are for paper worksheets only.")
    uploads = await run_in_threadpool(read_uploads, images)
    course_id = record.course_id
    attempt_id = await run_in_threadpool(add_photos, store, course_id, record, item_id, uploads)
    await study.grades.request(store, course_id, attempt_id)
    return await run_in_threadpool(lambda: attempt_view(load(store, course_id), attempt_id))


def _sheet(store: StudyStore, worksheet_id: str, solutions: bool, fmt: str) -> Response:
    record = _read(store, worksheet_id)
    if solutions:
        with store.lock(record.course_id):
            record = _read(store, worksheet_id)
            if log_solutions(store, record.course_id, record):
                write_worksheet(store.layout, store.user_id, record)
    title = "Arbeitsblatt" if store.course(record.course_id).language == "de" else "Worksheet"
    sheet = build_sheet(
        store,
        record.course_id,
        worksheet_id,
        record.item_ids,
        record.attempts,
        title=f"{title} {record.plan_date.isoformat()}",
        minutes=None,
        worked_example_ids=record.worked_example_ids,
    )
    return sheet_response(
        store, record.course_id, worksheet_id, sheet, solutions=solutions, fmt=fmt
    )


@router.get(BASE + "/pdf")
def questions(worksheet_id: str, store: Store, fmt: Format = "pdf") -> Response:
    return _sheet(store, worksheet_id, False, fmt)


@router.get(BASE + "/solutions/pdf")
def solutions(worksheet_id: str, store: Store, fmt: Format = "pdf") -> Response:
    return _sheet(store, worksheet_id, True, fmt)
