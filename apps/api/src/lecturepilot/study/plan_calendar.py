"""Local-calendar facts for one course: today, study days left, runway phase, mixed share.

"Days remaining" counts study days from today up to but excluding the exam day, in the course
timezone (else the global one). Day arithmetic uses local dates, so DST changes never shift a
due date; elapsed-time rules (>=24 h) use absolute time in replay.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from lecturepilot.study.knowledge import Course
from lecturepilot.study.learner_state import LearnerState

NO_EXAM_HORIZON_DAYS = 30  # heuristic horizon for the success gap when no exam date is set
ENDGAME_FRACTION = 0.2
FINAL_WINDOW = (3, 1)  # [exam - 3 d, exam - 1 d]
SEALED_WINDOW = (5, 3)  # sealed paper 3-5 days before the exam


@dataclass(frozen=True)
class CourseCalendar:
    tz: ZoneInfo
    today: date
    exam_date: date | None
    status: str  # active | no_exam | exam_today | exam_passed
    days_remaining: int | None
    runway_days: int | None

    @property
    def last_study_day(self) -> date | None:
        return self.exam_date - timedelta(days=1) if self.exam_date else None

    @property
    def can_study(self) -> bool:
        return self.status in ("active", "no_exam")

    @property
    def final_day(self) -> bool:
        return self.days_remaining == 1

    @property
    def endgame(self) -> bool:
        if self.days_remaining is None or self.runway_days is None:
            return False
        return self.days_remaining <= max(1, math.ceil(ENDGAME_FRACTION * self.runway_days))

    @property
    def elapsed_fraction(self) -> float:
        if self.days_remaining is None or not self.runway_days:
            return 0.0
        return min(1.0, max(0.0, 1 - self.days_remaining / self.runway_days))

    @property
    def mixed_share(self) -> float:
        """Share of minutes for mixed exam-style items; rises as the exam approaches."""
        if self.status == "no_exam":
            return 0.2
        if not self.can_study:
            return 0.0
        if self.endgame:
            return 0.6
        return round(min(0.6, 0.1 + 0.5 * self.elapsed_fraction), 3)

    @property
    def phase(self) -> str:
        if self.status == "no_exam":
            return "steady"
        if not self.can_study:
            return "none"
        if self.final_day:
            return "final_day"
        if self.endgame:
            return "endgame"
        return "acquisition" if self.elapsed_fraction < 0.5 else "consolidation"

    def local_date(self, ts: datetime) -> date:
        return ts.astimezone(self.tz).date()

    def days_remaining_on(self, day: date) -> int:
        if self.exam_date is None:
            return NO_EXAM_HORIZON_DAYS
        return max(0, (self.exam_date - day).days)

    def window(self, bounds: tuple[int, int]) -> tuple[date, date] | None:
        if self.exam_date is None:
            return None
        return (
            self.exam_date - timedelta(days=bounds[0]),
            self.exam_date - timedelta(days=bounds[1]),
        )

    def in_window(self, bounds: tuple[int, int], day: date | None = None) -> bool:
        span = self.window(bounds)
        return span is not None and span[0] <= (day or self.today) <= span[1]


def course_calendar(
    course: Course, state: LearnerState, now: datetime, default_tz: str
) -> CourseCalendar:
    if now.tzinfo is None:
        raise ValueError("planning needs a timezone-aware `now`")
    tz = ZoneInfo(course.timezone or default_tz)
    today = now.astimezone(tz).date()
    exam = course.exam_date
    if exam is None:
        return CourseCalendar(tz, today, None, "no_exam", None, None)
    if exam < today:
        return CourseCalendar(tz, today, exam, "exam_passed", 0, None)
    if exam == today:
        return CourseCalendar(tz, today, exam, "exam_today", 0, None)
    start = state.first_activity.astimezone(tz).date() if state.first_activity else today
    runway = max(1, (exam - min(start, today)).days)
    return CourseCalendar(tz, today, exam, "active", (exam - today).days, runway)


def round_half_up(value: float) -> int:
    return math.floor(value + 0.5)
