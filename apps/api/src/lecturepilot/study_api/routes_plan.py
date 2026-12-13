"""Plan routes: settings, today's plan and owner overrides."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from lecturepilot.study.events import HelpOpened, PlanOverridden, Relevance
from lecturepilot.study_api.attempt_models import CriterionView
from lecturepilot.study_api.context import study_store
from lecturepilot.study_api.item_wire import ItemView, bank_item_view
from lecturepilot.study_api.mock_store import require_no_exam_conditions
from lecturepilot.study_api.plan_entries import course_plan
from lecturepilot.study_api.settings import (
    StudySettings,
    read_settings,
    valid_timezone,
    write_settings,
)
from lecturepilot.study_api.store import StudyStore
from lecturepilot.study_api.today import more_view, today_view
from lecturepilot.study_api.today_models import MoreView, TodayView

router = APIRouter()
Store = Annotated[StudyStore, Depends(study_store)]
Timezone = Annotated[str | None, Query(max_length=64)]  # as sent to GET /study/today


class OverrideBody(BaseModel):
    """`set_course_minutes` sets this course's time available per day; `deprioritise` sets
    concepts aside (no new work on them) and `reprioritise` brings them back;
    `set_relevance` records the learner's call on how likely concepts are examined."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["set_course_minutes", "deprioritise", "reprioritise", "set_relevance"]
    value: int | None = Field(default=None, ge=0, le=1440)
    concept_ids: list[str] | None = Field(default=None, max_length=200)
    relevance: Relevance | None = None


class MoreBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: str | None = Field(default=None, max_length=200)
    minutes: int = Field(default=30, ge=1, le=600)
    timezone: str | None = Field(default=None, max_length=64)


def _check_timezone(timezone: str | None) -> None:
    if timezone:
        try:
            valid_timezone(timezone)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error


@router.get("/study/settings")
def get_settings(store: Store) -> StudySettings:
    return read_settings(store.layout)


@router.put("/study/settings")
def put_settings(body: StudySettings, store: Store) -> StudySettings:
    return write_settings(store.layout, body)


@router.get("/study/today", response_model_exclude_none=True)
def today(store: Store, timezone: Timezone = None) -> TodayView:
    _check_timezone(timezone)
    return today_view(store, timezone)


@router.post("/study/today/more", response_model_exclude_none=True)
def more(body: MoreBody, store: Store) -> MoreView:
    """Keep going beyond today's minutes; changes nothing (POST for the body)."""
    _check_timezone(body.timezone)
    return more_view(store, body.course_id, body.minutes, body.timezone)


@router.post("/courses/{course_id}/study/overrides", status_code=204)
def override(course_id: str, body: OverrideBody, store: Store) -> Response:
    if body.kind == "set_course_minutes" and body.value is None:
        raise HTTPException(422, "set_course_minutes needs a value in minutes.")
    if (body.kind == "set_relevance") != (body.relevance is not None):
        raise HTTPException(422, "relevance is sent exactly with set_relevance.")
    snapshot = store.require_snapshot(course_id)
    concept_ids = None
    if body.kind != "set_course_minutes":
        known = {c.id for c in snapshot.concepts}
        if not body.concept_ids or not set(body.concept_ids) <= known:
            raise HTTPException(422, f"{body.kind} needs known concept_ids.")
        concept_ids = sorted(set(body.concept_ids))
    event = store.event(
        PlanOverridden,
        course_id,
        action=body.kind,
        minutes=body.value if body.kind == "set_course_minutes" else None,
        concept_ids=concept_ids,
        relevance=body.relevance,
    )
    store.append(course_id, event)
    return Response(status_code=204)


class WorkedExampleView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item: ItemView
    worked_solution_markdown: str  # never empty: the worked solution, else the reference
    criteria: list[CriterionView]


@router.get("/courses/{course_id}/study/worked-examples/{item_id}")
def worked_example(
    course_id: str, item_id: str, store: Store, timezone: Timezone = None
) -> WorkedExampleView:
    """Today's planned worked example, keep-going entries included (or an item whose
    solution was already seen). Opening it is logged as studied: the item is no longer fresh
    for practice. An item without a
    worked solution or reference is 404 `no_worked_example`, before anything is logged."""
    require_no_exam_conditions(store, course_id, "Worked examples")
    with store.lock(course_id):
        item = store.item(course_id, item_id)
        if item.status == "sealed":
            raise HTTPException(404, "Item not found.")
        private = item.private
        markdown = (private.worked_solution or "").strip() or (private.reference or "").strip()
        if not markdown:
            raise HTTPException(
                404,
                {"code": "no_worked_example", "message": "This problem has no worked solution."},
            )
        state = store.state(course_id)
        plan = course_plan(store, course_id, timezone)
        planned = plan is not None and any(
            e.worked_example_item_id == item_id
            for e in [*plan.entries, *plan.pending, *plan.more]  # keep going counts too
        )
        seen = item_id in state.exposed_items or any(
            a.item_id == item_id and a.revealed for a in state.attempts
        )
        if not (planned or seen):
            raise HTTPException(409, "This worked example is not part of today's plan.")
        if any(a.item_id == item_id for a in state.open_attempts()):
            raise HTTPException(409, "Finish your open attempt on this problem first.")
        store.append(
            course_id,
            store.event(HelpOpened, course_id, item, level="solution", before_commit=False),
        )
    return WorkedExampleView(
        item=bank_item_view(item, store.materials(course_id)),
        worked_solution_markdown=markdown,
        criteria=[
            CriterionView(id=c.id, text=c.text, points=c.points, facet=c.facet, required=c.required)
            for c in private.criteria
        ],
    )
