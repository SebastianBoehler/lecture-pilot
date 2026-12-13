"""Planner inputs and outputs. Every planned entry carries a human-readable `reason`."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from lecturepilot.study.events import IssueMode
from lecturepilot.study.knowledge import Course, KnowledgeSnapshot
from lecturepilot.study.learner_state import LearnerState
from lecturepilot.study.records import StrictRecord
from lecturepilot.study.workflow import WorkflowStage

EntryKind = Literal[
    "resume",
    "review",
    "learn",
    "lesson",
    "probe",
    "mixed",
    "placement",
    "mock",
    "sealed_mock",
    "error_review",
]
CourseStatus = Literal["active", "no_exam", "exam_today", "exam_passed"]
Phase = Literal[
    "placement", "acquisition", "consolidation", "endgame", "final_day", "steady", "none"
]
DueRule = Literal[
    "failure",
    "high_confidence_error",
    "unverified",
    "assisted_success",
    "low_confidence_mcq",
    "success",
    "self_marked_success",
    "final_window",
]
Minutes = Annotated[int, Field(ge=0)]


class StudyBudget(StrictRecord):
    daily_minutes: Minutes
    timezone: str
    course_minutes: dict[str, Minutes] = Field(default_factory=dict)  # owner overrides

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError(f"unknown IANA timezone: {value}") from error
        return value


class CoursePlanInput(StrictRecord):
    course: Course
    knowledge: KnowledgeSnapshot
    state: LearnerState

    @model_validator(mode="after")
    def _consistent(self) -> CoursePlanInput:
        ids = {self.course.id, self.knowledge.course_id, self.state.course_id}
        if len(ids) != 1:
            raise ValueError(f"course, knowledge and state disagree on course id: {sorted(ids)}")
        if self.state.knowledge_revision != self.knowledge.revision:
            raise ValueError("learner state was replayed against a different knowledge revision")
        return self


class FamilySchedule(StrictRecord):
    """When an item family is next due, by which labelled heuristic, and the real gap."""

    family_id: str
    concept_ids: list[str]
    rule: DueRule
    last_attempt_id: str | None
    due_on: date | None
    intended_gap_days: int | None
    actual_gap_days: int | None
    clipped: bool = False
    variant: Literal["standard", "without_choices"] = "standard"
    reason: str


class PlanEntry(StrictRecord):
    course_id: str
    kind: EntryKind
    mode: IssueMode | None
    item_ids: list[str] = Field(default_factory=list)
    concept_ids: list[str] = Field(default_factory=list)
    family_id: str | None = None
    attempt_ids: list[str] = Field(default_factory=list)
    worked_example_item_id: str | None = None
    est_minutes: Minutes
    reason: str
    heuristic: bool = True
    hide_method_title: bool = False
    variant: Literal["standard", "without_choices"] = "standard"
    due_on: date | None = None
    overdue_days: int | None = None
    stage: WorkflowStage | None = None  # resume of an answered attempt: the next step


class DisplacedEntry(StrictRecord):
    entry: PlanEntry
    reason: str


class UncoveredTopic(StrictRecord):
    concept_id: str
    title: str
    exam_weight: float
    state: str
    reason: str
    at_risk: bool


class NeedsProblem(StrictRecord):
    concept_id: str
    family_id: str | None
    reason: str


class CourseAllocation(StrictRecord):
    course_id: str
    minutes: Minutes
    pinned: bool
    days_remaining: int | None
    urgency: float
    uncovered_weight: float
    reassigned_minutes: Minutes = 0  # minutes other courses could not use, given to this one
    reason: str


class CoursePlan(StrictRecord):
    course_id: str
    status: CourseStatus
    phase: Phase
    today: date
    days_remaining: int | None
    minutes: Minutes  # funded minutes left today (allocation minus work already done today)
    planned_minutes: Minutes
    spent_today_minutes: Minutes = 0
    mixed_share: float  # target share of mixed work actually applied today
    entries: list[PlanEntry]
    pending: list[PlanEntry] = Field(default_factory=list)  # open attempts beyond the budget
    displaced: list[DisplacedEntry]
    uncovered_topics: list[UncoveredTopic]
    needs_another_problem: list[NeedsProblem]
    schedule: list[FamilySchedule]
    messages: list[str]


class Plan(StrictRecord):
    generated_at: datetime
    timezone: str
    daily_minutes: Minutes
    allocations: list[CourseAllocation]
    courses: list[CoursePlan]

    def course(self, course_id: str) -> CoursePlan:
        return next(c for c in self.courses if c.course_id == course_id)
