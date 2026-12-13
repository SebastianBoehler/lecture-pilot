"""Pure planner: `plan(courses, now, budget) -> Plan` (spec §4).

Each `CoursePlanInput` bundles one course with its knowledge snapshot and replayed learner
state; each course plans within its own time available (`plan_allocation`). The
planner reads evidence states only; shadow models never enter here. Same input, same plan.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from lecturepilot.study.plan_allocation import allocate
from lecturepilot.study.plan_calendar import course_calendar
from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_course import plan_course
from lecturepilot.study.plan_pace import pace
from lecturepilot.study.plan_models import CoursePlanInput, Plan, StudyBudget


def plan(courses: Sequence[CoursePlanInput], now: datetime, budget: StudyBudget) -> Plan:
    if now.tzinfo is None:
        raise ValueError("plan needs a timezone-aware `now`")
    ids = [c.course.id for c in courses]
    if len(set(ids)) != len(ids):
        raise ValueError("each course may appear only once in a plan")
    for c in courses:
        if c.state.as_of > now:
            raise ValueError(
                f"learner state of {c.course.id} was replayed to {c.state.as_of.isoformat()}, "
                "in the future of the planning instant"
            )
    learner = pace(courses, ZoneInfo(budget.timezone))
    contexts = {
        c.course.id: CourseContext(
            c, course_calendar(c.course, c.state, now, budget.timezone), learner
        )
        for c in courses
    }
    allocations = allocate(list(contexts.values()), budget)
    plans = {
        a.course_id: plan_course(contexts[a.course_id], a.minutes, paused=a.basis == "closed")
        for a in allocations
    }
    return Plan(
        generated_at=now,
        timezone=budget.timezone,
        daily_minutes=sum(a.minutes for a in allocations),
        allocations=allocations,
        courses=[plans[a.course_id] for a in allocations],
    )
