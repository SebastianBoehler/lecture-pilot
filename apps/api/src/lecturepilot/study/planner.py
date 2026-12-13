"""Pure planner: `plan(courses, now, budget) -> Plan` (spec §4).

Each `CoursePlanInput` bundles one course with its knowledge snapshot and replayed learner
state, so several courses with different exam dates share one global daily budget. The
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
from lecturepilot.study.plan_models import (
    CourseAllocation,
    CoursePlan,
    CoursePlanInput,
    Plan,
    StudyBudget,
)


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
            c,
            course_calendar(c.course, c.state, now, budget.timezone),
            learner,
            budget.daily_minutes,
        )
        for c in courses
    }
    allocations = allocate(list(contexts.values()), budget)
    plans = {a.course_id: plan_course(contexts[a.course_id], a.minutes) for a in allocations}
    allocations = _reassign(contexts, allocations, plans)
    return Plan(
        generated_at=now,
        timezone=budget.timezone,
        daily_minutes=budget.daily_minutes,
        settings_daily_minutes=budget.settings_minutes,
        learned_daily_minutes=budget.learned_minutes,
        allocations=allocations,
        courses=[plans[a.course_id] for a in allocations],
    )


def _reassign(
    contexts: dict[str, CourseContext],
    allocations: list[CourseAllocation],
    plans: dict[str, CoursePlan],
) -> list[CourseAllocation]:
    """Minutes an unpinned course cannot use (nothing small enough fits its share) go to the
    other unpinned courses, most urgent first, so the day's budget is not silently lost.
    Pins stay as set; the total planned never exceeds the daily budget."""
    flexible = [a for a in allocations if not a.pinned and contexts[a.course_id].cal.can_study]
    spare = sum(max(0, plans[a.course_id].minutes - plans[a.course_id].planned_minutes)
                for a in flexible)  # fmt: skip
    out = {a.course_id: a for a in allocations}
    for row in flexible:
        if spare <= 0:
            break
        before = plans[row.course_id]
        own_unused = max(0, before.minutes - before.planned_minutes)  # already part of spare
        trial = plan_course(contexts[row.course_id], row.minutes - own_unused + spare)
        gain = trial.planned_minutes - before.planned_minutes
        if gain > 0:
            plans[row.course_id] = trial
            spare -= gain
            out[row.course_id] = row.model_copy(
                update={
                    "reassigned_minutes": gain,
                    "reason": f"{row.reason}; +{gain} min other courses could not use",
                }
            )
    return [out[a.course_id] for a in allocations]
