"""One time budget per course (PACE.md §7): what the learner has shown they have.

A course's time available today is the owner's pin (budget.course_minutes, then a replayed
`set_course_minutes`, then the course's own `daily_minutes`), else the median of its measured
study minutes per day (`plan_pace.learned_minutes`) when that exceeds the default, else the
default. Measured time only ever raises the plan: a learner who does what the plan offers
must not shrink tomorrow's plan, and keeping going always offers more. There is no shared day total to split; the plan's total is their sum. Courses are
ordered most urgent first: the soonest exam, else the shortest finish horizon at the
learner's pace.
"""

from __future__ import annotations

from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_models import CourseAllocation, StudyBudget
from lecturepilot.study.plan_pace import learned_minutes


def urgency(ctx: CourseContext) -> float:
    if not ctx.cal.can_study:
        return 0.0
    if ctx.cal.status == "no_exam":
        return 1 / max(1, ctx.horizon_days())  # finishing at your pace, then retention
    return 1 / max(1, ctx.cal.days_remaining or 1)


def _pinned(ctx: CourseContext, budget: StudyBudget) -> int | None:
    if ctx.course_id in budget.course_minutes:
        return budget.course_minutes[ctx.course_id]
    if ctx.state.course_minutes_override is not None:
        return ctx.state.course_minutes_override
    return ctx.course.daily_minutes


def allocate(contexts: list[CourseContext], budget: StudyBudget) -> list[CourseAllocation]:
    rows = {ctx.course_id: _row(ctx, budget) for ctx in contexts}
    return sorted(rows.values(), key=lambda r: (-r.urgency, r.course_id))


def _row(ctx: CourseContext, budget: StudyBudget) -> CourseAllocation:
    cal = ctx.cal
    if not cal.can_study:
        minutes, basis = 0, "closed"
    elif not (ctx.concepts or ctx.items):
        minutes, basis = 0, "empty"
    elif (pin := _pinned(ctx, budget)) is not None:
        minutes, basis = pin, "pinned" if pin > 0 else "closed"  # an explicit 0 pauses it
    elif (learned := learned_minutes(ctx.data, cal.tz, cal.today) or 0) > budget.default_minutes:
        minutes, basis = learned, "learned"
    else:
        minutes, basis = budget.default_minutes, "default"
    ctx.daily_minutes = minutes  # the pace horizon falls back on it
    return CourseAllocation(
        course_id=ctx.course_id,
        minutes=minutes,
        basis=basis,
        days_remaining=cal.days_remaining,
        urgency=round(urgency(ctx), 6),
    )
