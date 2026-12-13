"""Pure planner: `plan(courses, now, budget) -> Plan` (spec §4).

Each `CoursePlanInput` bundles one course with its knowledge snapshot and replayed learner
state, so several courses with different exam dates share one global daily budget. The
planner reads evidence states only; shadow models never enter here. Same input, same plan.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from lecturepilot.study.plan_allocation import allocate
from lecturepilot.study.plan_calendar import course_calendar
from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_course import plan_course
from lecturepilot.study.plan_models import CoursePlanInput, Plan, StudyBudget


def plan(courses: Sequence[CoursePlanInput], now: datetime, budget: StudyBudget) -> Plan:
    if now.tzinfo is None:
        raise ValueError("plan needs a timezone-aware `now`")
    ids = [c.course.id for c in courses]
    if len(set(ids)) != len(ids):
        raise ValueError("each course may appear only once in a plan")
    contexts = {
        c.course.id: CourseContext(c, course_calendar(c.course, c.state, now, budget.timezone))
        for c in courses
    }
    allocations = allocate(list(contexts.values()), budget)
    return Plan(
        generated_at=now,
        timezone=budget.timezone,
        daily_minutes=budget.daily_minutes,
        allocations=allocations,
        courses=[plan_course(contexts[a.course_id], a.minutes) for a in allocations],
    )
