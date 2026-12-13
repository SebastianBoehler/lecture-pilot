"""Deadline risk (heuristic): will the open concepts be secured before the exam at the
learner's observed pace? If not, one concrete proposal the learner accepts with one tap.

Minutes per open concept come from the observed pace (today's course minutes / concepts
first secured per study day) once there is enough history, else from the planner's own
estimate (lesson, first attempt and two delayed checks at the measured time factor). The
proposal adds minutes per day when that closes the gap with at most `MAX_EXTRA_PER_DAY`;
otherwise it names the lowest-priority open concepts to set aside until the rest fits (never
the highest-priority one).
"""

from __future__ import annotations

import math

from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_models import DeadlineRisk, RiskProposal
from lecturepilot.study.plan_pace import finish_pace

UNCOVERED_STATES = frozenset({"untested", "needs_work", "relearning"})
MAX_EXTRA_PER_DAY = 60
ROUND_TO = 5


def open_concepts(ctx: CourseContext) -> list[str]:
    """Active concepts not yet secured, highest priority first."""
    pending = [
        c for c in ctx.concepts if ctx.active(c) and ctx.concept_state(c) in UNCOVERED_STATES
    ]
    return sorted(pending, key=lambda c: (-ctx.weight(c), c))


def concept_minutes(ctx: CourseContext, concept_id: str, minutes: int) -> int:
    rate = finish_pace(ctx.state, ctx.cal.tz)
    if rate and minutes:
        return math.ceil(minutes / rate)
    return ctx.learn_cost(concept_id)


def deadline_risk(ctx: CourseContext, minutes: int) -> DeadlineRisk | None:
    days = ctx.cal.days_remaining
    if ctx.cal.status != "active" or not days:
        return None
    pending = open_concepts(ctx)
    costs = {c: concept_minutes(ctx, c, minutes) for c in pending}
    needed = sum(costs.values())
    capacity = minutes * days
    if needed <= capacity:
        return None
    short = needed - capacity
    extra = ROUND_TO * math.ceil(short / days / ROUND_TO)
    if extra <= MAX_EXTRA_PER_DAY:
        proposal = RiskProposal(kind="add_minutes", minutes_per_day=extra)
    else:
        dropped: list[str] = []
        freed = 0
        for concept_id in reversed(pending[1:]):  # the top topic is never set aside
            if freed >= short:
                break
            dropped.append(concept_id)
            freed += costs[concept_id]
        proposal = RiskProposal(kind="deprioritise", concept_ids=sorted(dropped))
    return DeadlineRisk(needed_minutes=needed, capacity_minutes=capacity, proposal=proposal)
