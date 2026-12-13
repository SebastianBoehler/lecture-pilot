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
    "reentry",
]
CourseStatus = Literal["active", "no_exam", "exam_today", "exam_passed"]
Phase = Literal["acquisition", "consolidation", "endgame", "final_day", "steady", "none"]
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
CheckPhase = Literal["mastery", "maintenance"]
Minutes = Annotated[int, Field(ge=0)]
NoteParam = str | int | float | list[str]


class PlanNote(StrictRecord):
    """Learner-facing text as a code and parameters; the client renders it (en/de). The codes
    and their parameters are listed in docs/study-plan-codes.md."""

    code: str
    params: dict[str, NoteParam] = Field(default_factory=dict)


def note(code: str, **params: NoteParam) -> PlanNote:
    return PlanNote(code=code, params=params)


class StudyBudget(StrictRecord):
    default_minutes: Minutes  # time per day for a course without a pin or measured history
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
    # Success checks: mastery (until demonstrated after a delay) or maintenance; the check
    # counts from `earliest_at` (one sleep after the last step); `due_on` is a latest-by date.
    phase: CheckPhase | None = None
    mastery_step: int | None = None  # 1 or 2: which delayed check this is
    earliest_at: datetime | None = None
    multiplier: float = 1.0  # gap multiplier from the learner's delayed checks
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
    check_phase: CheckPhase | None = None
    mastery_step: int | None = None
    pulled_forward: bool = False  # due later; offered now because the minimum delay holds
    placement_step: int | None = None  # 1-based number of this probe in the placement check
    placement_total: int | None = None  # probes answered, open and planned so far


class DisplacedEntry(StrictRecord):
    entry: PlanEntry
    reason: PlanNote


class UncoveredTopic(StrictRecord):
    concept_id: str
    title: str
    exam_weight: float
    state: str
    reason: PlanNote
    at_risk: bool


class NeedsProblem(StrictRecord):
    concept_id: str
    family_id: str | None
    reason: PlanNote


class Reentry(StrictRecord):
    """Back after a break: a short uncued recall of the most decayed passed concepts."""

    days_away: int  # whole days without study before today
    concept_ids: list[str]  # the diagnostic's concepts
    remaining: list[str]  # those not yet attempted today


class RiskProposal(StrictRecord):
    kind: Literal["add_minutes", "deprioritise"]
    minutes_per_day: Minutes | None = None  # add_minutes: extra minutes per day
    concept_ids: list[str] = Field(default_factory=list)  # deprioritise: topics to set aside


class DeadlineRisk(StrictRecord):
    needed_minutes: Minutes
    capacity_minutes: Minutes
    proposal: RiskProposal
    unavoidable: bool = False  # the gap remains even after accepting the proposal


class CourseAllocation(StrictRecord):
    """A course's time available today and where it comes from."""

    course_id: str
    minutes: Minutes
    basis: Literal["pinned", "learned", "default", "closed", "empty"]
    days_remaining: int | None
    urgency: float  # orders courses: 1 / days to the exam, else to finishing at your pace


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
    messages: list[PlanNote]
    # Keep going: work beyond today's minutes, offered now (displaced and deferred work,
    # checks that may be pulled forward), in the order it would be planned.
    more: list[PlanEntry] = Field(default_factory=list)
    reentry: Reentry | None = None
    deadline_risk: DeadlineRisk | None = None


class Plan(StrictRecord):
    generated_at: datetime
    timezone: str
    daily_minutes: Minutes  # derived: the sum of the courses' time available
    allocations: list[CourseAllocation]
    courses: list[CoursePlan]

    def course(self, course_id: str) -> CoursePlan:
        return next(c for c in self.courses if c.course_id == course_id)
