"""Wire models of `GET /study/today` (the planner's Plan plus entry ids and public text)."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import model_serializer

from lecturepilot.study.plan_models import CourseAllocation, NeedsProblem, UncoveredTopic
from lecturepilot.study_api.item_wire import Wire


class EntryView(Wire):
    entry_id: str
    course_id: str
    kind: str
    mode: str | None
    label: str
    public_reason: str
    reason: str | None = None  # omitted when hide_method_title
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
    due_on: date | None = None
    overdue_days: int | None = None
    mock_id: str | None = None  # a resume entry for an open mock: open the mock, not an item
    worksheet_id: str | None = None  # a resume entry for an open worksheet
    # resume of an answered attempt: rate_confidence | reveal | self_mark | correct
    stage: str | None = None


class DisplacedView(Wire):
    entry: EntryView
    reason: str


class CourseToday(Wire):
    course_id: str
    title: str
    exam_date: date | None = None
    ready: bool
    days_remaining: int | None = None
    status: str | None = None
    phase: str | None = None
    minutes: int = 0
    planned_minutes: int = 0
    spent_today_minutes: int = 0
    mixed_share: float = 0.0
    entries: list[EntryView] = []
    pending: list[EntryView] = []
    displaced: list[DisplacedView] = []
    uncovered: list[UncoveredTopic] = []
    needs_another_problem: list[NeedsProblem] = []
    messages: list[str] = []
    open_worksheet_id: str | None = None

    @model_serializer(mode="wrap")
    def _nullable_keys(self, handler):
        """`phase` and `days_remaining` are always sent, null when unknown (the route omits
        other empty fields)."""
        data = handler(self)
        data.setdefault("phase", self.phase)
        data.setdefault("days_remaining", self.days_remaining)
        return data


class TodayView(Wire):
    date: date
    generated_at: datetime
    timezone: str
    daily_minutes: int
    total_minutes: int
    allocations: list[CourseAllocation]
    courses: list[CourseToday]
