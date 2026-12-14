"""Wire models of mocks and worksheets (docs/study-api.md, "Mocks" and "Worksheets")."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field

from lecturepilot.study_api.attempt_models import AnswerView, AttemptView
from lecturepilot.study_api.item_wire import ItemView, Wire

SetState = Literal["ready", "open", "finished", "submitted"]


class MockSummary(Wire):
    mock_id: str
    course_id: str
    kind: Literal["mock", "sealed"]
    delivery: Literal["browser", "paper"]
    timed: bool
    minutes: int
    created_at: datetime
    started_at: datetime | None
    ends_at: datetime | None
    now: datetime
    state: SetState
    gating: bool  # exam conditions hold now (tutor, lessons, new practice refused)
    exam_conditions_until: datetime | None  # when the gate lifts by itself, if it does
    submitted_at: datetime | None
    finished_at: datetime | None
    items: int


class MockList(Wire):
    mocks: list[MockSummary]
    now: datetime
    reserved_paper: Literal["none", "available", "open", "used"]


class MockPreview(Wire):
    question_count: int
    estimated_minutes: int  # sum of the questions' working-time estimates
    minutes: int  # the time limit a timed mock would get
    needs_confirmation: bool  # sealed paper outside its window: create needs outside_window_ok
    open_mock_id: str | None  # an open mock exists; creating returns it instead


class WorksheetSummary(Wire):
    worksheet_id: str
    course_id: str
    plan_date: date
    created_at: datetime
    finished_at: datetime | None
    items: int
    status: Literal["open", "awaiting_review", "done"]


class WorksheetList(Wire):
    worksheets: list[WorksheetSummary]


class ConceptResult(Wire):
    concept_id: str
    title: str
    score: float
    max_score: float
    items: int
    named_errors: list[str]


class AgreementRow(Wire):
    item_id: str
    attempt_id: str
    self_criteria: list[str] | None  # the learner's ticks (None: not self-graded yet)
    model_criteria: list[str] | None  # the machine grade (None: no photo or still pending)
    agree: bool | None
    verified: bool


class SetSummary(Wire):
    items: int
    graded_items: int  # self-graded or machine-graded
    score: float  # verified verdicts, else the self-grade
    max_score: float
    verified_score: float
    self_graded_score: float  # unverified self-grades only
    # Answers with no settled score yet (grade pending, uncertain or disputed, and no
    # self-grade): the total is incomplete until they are reviewed.
    unresolved_items: int = 0
    unresolved_item_ids: list[str] = []
    by_concept: list[ConceptResult]
    agreement: list[AgreementRow]


class SetView(Wire):
    """One mock or worksheet. `items`, `results` and `agreement` follow the same order;
    `attempts` and `answers` are keyed by item id."""

    kind: Literal["mock", "sealed", "worksheet"]
    mock_id: str | None = None
    worksheet_id: str | None = None
    course_id: str
    delivery: Literal["browser", "paper"]
    timed: bool
    minutes: int | None
    created_at: datetime
    started_at: datetime | None
    ends_at: datetime | None
    now: datetime
    state: SetState
    gating: bool
    exam_conditions_until: datetime | None
    finished_at: datetime | None = None
    submitted_at: datetime | None = None
    solutions_opened_before: datetime | None = None
    items: list[ItemView]
    attempts: dict[str, str]
    answers: dict[str, AnswerView]
    results: list[AttemptView] | None = None  # after finish or submit
    summary: SetSummary | None = None
    selection_note: str = ""
    worked_example_ids: list[str] = []


class CreateMock(Wire):
    kind: Literal["mock", "sealed"] = "mock"
    delivery: Literal["browser", "paper"] = "browser"
    timed: bool = True
    minutes: int | None = Field(default=None, ge=5, le=600)
    concept_ids: list[str] | None = None
    include_generated: bool = False
    outside_window_ok: bool = False
    timezone: str | None = Field(default=None, max_length=64)  # as sent to GET /study/today
    entry_id: str | None = Field(default=None, max_length=64)  # today's planned exam entry


class FinishBody(Wire):
    confidence: dict[str, Annotated[int, Field(ge=1, le=4)]] = {}  # item id -> 1..4


class SelfGradeBody(Wire):
    criteria_met: list[str]
    points: float | None = Field(default=None, ge=0)


class CreateWorksheet(Wire):
    course_id: str | None = None
    delivery: Literal["browser", "paper"] = "paper"  # print it, or answer it on screen
    entry_ids: list[str] | None = None
    timezone: str | None = Field(default=None, max_length=64)  # as sent to GET /study/today
