"""Split the global daily minutes across courses by urgency x uncovered exam weight.

Owner overrides (budget.course_minutes, then a replayed `set_course_minutes`, then the
course's own `daily_minutes`) are pinned first, most urgent course first. Pins together may
exceed the global default; the day then grows to fit them instead of silently cutting an
explicit choice. The rest is split proportionally with a deterministic largest-remainder
rounding.
"""

from __future__ import annotations

import math

from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_models import CourseAllocation, StudyBudget

NO_EXAM_URGENCY_DAYS = 60  # a course without an exam date ranks like one 60 days out
MIN_UNCOVERED = 0.05  # courses with only review left still get a share


def _urgency(ctx: CourseContext) -> float:
    days = ctx.cal.days_remaining
    if ctx.cal.status == "no_exam":
        return 1 / NO_EXAM_URGENCY_DAYS
    return 1 / max(1, days or 1) if ctx.cal.can_study else 0.0


def _pinned(ctx: CourseContext, budget: StudyBudget) -> int | None:
    if ctx.course_id in budget.course_minutes:
        return budget.course_minutes[ctx.course_id]
    if ctx.state.course_minutes_override is not None:
        return ctx.state.course_minutes_override
    return ctx.course.daily_minutes


def allocate(contexts: list[CourseContext], budget: StudyBudget) -> list[CourseAllocation]:
    ranked = sorted(contexts, key=lambda c: (-_urgency(c), c.course_id))
    studyable = [c for c in ranked if c.cal.can_study and (c.concepts or c.items)]
    pins = sum(pin for c in studyable if (pin := _pinned(c, budget)) is not None)
    remaining = max(budget.daily_minutes, pins)
    minutes: dict[str, int] = {}
    pinned: set[str] = set()
    scores: dict[str, float] = {}
    for ctx in ranked:
        if not ctx.cal.can_study or not (ctx.concepts or ctx.items):
            minutes[ctx.course_id] = 0
            continue
        pin = _pinned(ctx, budget)
        if pin is not None:
            minutes[ctx.course_id] = min(pin, remaining)
            remaining -= minutes[ctx.course_id]
            pinned.add(ctx.course_id)
        else:
            scores[ctx.course_id] = _urgency(ctx) * max(MIN_UNCOVERED, ctx.uncovered_fraction())
    minutes.update(_largest_remainder(scores, remaining))
    return [_row(ctx, minutes[ctx.course_id], ctx.course_id in pinned) for ctx in ranked]


def _largest_remainder(scores: dict[str, float], total: int) -> dict[str, int]:
    weight = sum(scores.values())
    if not scores or weight <= 0 or total <= 0:
        return {cid: 0 for cid in scores}
    exact = {cid: total * score / weight for cid, score in scores.items()}
    floors = {cid: math.floor(value) for cid, value in exact.items()}
    left = total - sum(floors.values())
    order = sorted(exact, key=lambda cid: (-(exact[cid] - floors[cid]), cid))
    for cid in order[:left]:
        floors[cid] += 1
    return floors


def _row(ctx: CourseContext, minutes: int, pinned: bool) -> CourseAllocation:
    cal = ctx.cal
    uncovered = ctx.uncovered_fraction()
    if cal.status == "exam_passed":
        reason = "Exam date has passed: no study time allocated"
    elif cal.status == "exam_today":
        reason = "Exam is today: no new study time allocated"
    elif not (ctx.concepts or ctx.items):
        reason = "No concepts or items yet: add and process materials first"
    elif pinned:
        reason = f"Pinned by you at {minutes} min/day"
    else:
        when = (
            f"{cal.days_remaining} study day(s) to the exam"
            if cal.days_remaining is not None
            else "no exam date (treated as 60 days out)"
        )
        reason = f"{when} x {round(100 * uncovered)}% of exam weight not yet secure"
    return CourseAllocation(
        course_id=ctx.course_id,
        minutes=minutes,
        pinned=pinned,
        days_remaining=cal.days_remaining,
        urgency=round(_urgency(ctx), 6),
        uncovered_weight=round(uncovered, 6),
        reason=reason,
    )
