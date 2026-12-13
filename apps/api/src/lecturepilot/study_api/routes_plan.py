"""Plan routes: settings, today's plan and owner overrides."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from lecturepilot.study.events import PlanOverridden
from lecturepilot.study_api.context import study_store
from lecturepilot.study_api.settings import (
    StudySettings,
    read_settings,
    valid_timezone,
    write_settings,
)
from lecturepilot.study_api.store import StudyStore
from lecturepilot.study_api.today import today_view
from lecturepilot.study_api.today_models import TodayView

router = APIRouter()
Store = Annotated[StudyStore, Depends(study_store)]


class OverrideBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["skip_placement", "set_course_minutes"]
    value: int | None = Field(default=None, ge=0, le=1440)


@router.get("/study/settings")
def get_settings(store: Store) -> StudySettings:
    return read_settings(store.layout)


@router.put("/study/settings")
def put_settings(body: StudySettings, store: Store) -> StudySettings:
    return write_settings(store.layout, body)


@router.get("/study/today", response_model_exclude_none=True)
def today(
    store: Store,
    timezone: Annotated[str | None, Query(max_length=64)] = None,
    locale: Annotated[str | None, Query(max_length=16)] = None,
) -> TodayView:
    if timezone:
        try:
            valid_timezone(timezone)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
    return today_view(store, timezone, locale)


@router.post("/courses/{course_id}/study/overrides", status_code=204)
def override(course_id: str, body: OverrideBody, store: Store) -> Response:
    if body.kind == "set_course_minutes" and body.value is None:
        raise HTTPException(422, "set_course_minutes needs a value in minutes.")
    store.require_snapshot(course_id)
    event = store.event(
        PlanOverridden,
        course_id,
        action=body.kind,
        minutes=body.value if body.kind == "set_course_minutes" else None,
    )
    store.append(course_id, event)
    return Response(status_code=204)
