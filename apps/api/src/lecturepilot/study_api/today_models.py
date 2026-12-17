"""Wire models of `GET /study/today` and `POST /study/today/more` (the planner's plan plus
entry ids, text codes and the server's next action)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import model_serializer

from lecturepilot.study.plan_models import NeedsProblem, PlanNote, Reentry, UncoveredTopic
from lecturepilot.study_api.item_wire import Wire


class EntryView(Wire):
    entry_id: str
    course_id: str
    kind: str
    mode: str | None
    text: PlanNote  # label and public reason, rendered by the client from the code
    reason: str | None = None  # the planner's English reason; omitted when hide_method_title
    item_ids: list[str]
    item_id: str | None = None  # first item of the entry not yet attempted today
    concept_ids: list[str]
    concept_id: str | None = None
    attempt_ids: list[str]
    attempt_id: str | None = None
    worked_example_item_id: str | None = None
    est_minutes: int
    hide_method_title: bool
    variant: str
    due_on: date | None = None  # latest-by date of a check
    overdue_days: int | None = None
    check_phase: Literal["mastery", "maintenance"] | None = None
    mastery_step: int | None = None  # 1 or 2: which later-day mastery check
    pulled_forward: bool = False  # due later; offered now because the minimum delay holds
    mock_id: str | None = None  # a resume entry for an open mock: open the mock, not an item
    worksheet_id: str | None = None  # a resume entry for an open worksheet
    # resume of an answered attempt: rate_confidence | reveal | self_mark | correct
    stage: str | None = None


class DisplacedView(Wire):
    entry: EntryView
    reason: PlanNote


class NextAction(Wire):
    """What Start opens, chosen by the server: an open mock or worksheet first (exam
    conditions gate everything else), then an open attempt, then today's next entry, then the
    next entry beyond today's minutes (`beyond_today`), else a setup step."""

    kind: Literal["set", "attempt", "entry", "setup"]
    entry_id: str | None = None
    attempt_id: str | None = None
    mock_id: str | None = None
    worksheet_id: str | None = None
    setup: Literal["build_knowledge"] | None = None
    beyond_today: bool = False


class Waiting(Wire):
    """Why there is no next action: `waiting_for_sleep` (a check counts from `until`),
    `next_check` (the next check is due on `on`), `needs_problems`, `exam_today`,
    `exam_passed`, `paused` (pinned to 0 minutes) or `all_done`."""

    code: Literal[
        "waiting_for_sleep",
        "next_check",
        "needs_problems",
        "exam_today",
        "exam_passed",
        "paused",
        "all_done",
    ]
    until: datetime | None = None
    on: date | None = None


class Accept(Wire):
    method: Literal["POST"]
    path: str
    body: dict[str, Any]


class ProposalView(Wire):
    kind: Literal["add_minutes", "deprioritise"]
    minutes_per_day: int | None = None
    concept_ids: list[str] = []
    accept: Accept  # the one-tap request that applies the proposal


class DeadlineRiskView(Wire):
    needed_minutes: int
    capacity_minutes: int
    proposal: ProposalView
    unavoidable: bool = False  # even accepting leaves a gap: say so, still offer the step


class CourseToday(Wire):
    course_id: str
    title: str
    exam_date: date | None = None
    ready: bool
    days_remaining: int | None = None
    status: str | None = None
    phase: str | None = None
    time_available: int = 0  # this course's minutes today: pinned, learned or default
    time_basis: str | None = None  # pinned | learned | default | closed | empty
    minutes: int = 0  # time available left after work already done today
    planned_minutes: int = 0
    spent_today_minutes: int = 0
    mixed_share: float = 0.0
    next_action: NextAction | None = None
    waiting: Waiting | None = None  # set exactly when next_action is null
    entries: list[EntryView] = []
    more_available: int = 0  # entries offered beyond today's minutes (POST /study/today/more)
    pending: list[EntryView] = []
    displaced: list[DisplacedView] = []
    uncovered: list[UncoveredTopic] = []
    needs_another_problem: list[NeedsProblem] = []
    messages: list[PlanNote] = []
    reentry: Reentry | None = None
    deadline_risk: DeadlineRiskView | None = None
    open_worksheet_id: str | None = None
    review_mock_ids: list[str] = []

    @model_serializer(mode="wrap")
    def _nullable_keys(self, handler):
        """`phase`, `days_remaining` and `next_action` are always sent, null when unknown
        (the route omits other empty fields)."""
        data = handler(self)
        data.setdefault("phase", self.phase)
        data.setdefault("days_remaining", self.days_remaining)
        data.setdefault("next_action", None)
        return data


class TodayView(Wire):
    date: date
    generated_at: datetime
    timezone: str
    total_minutes: int  # planned minutes over all courses
    courses: list[CourseToday]


class MoreView(Wire):
    entries: list[EntryView]
    available: int  # entries still offered beyond these
