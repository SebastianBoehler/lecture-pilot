"""Deadline risk (heuristic): will the open concepts be secured before the exam at the
learner's observed pace? If not, one concrete proposal the learner accepts with one tap.

Minutes per open concept come from the observed pace (today's course minutes / concepts
first secured per study day) once there is enough history, else from the planner's own
estimate (lesson, first attempt and two delayed checks at the measured time factor). The
proposal adds minutes per day when that closes the gap with at most `MAX_EXTRA_PER_DAY`;
otherwise it names the lowest-priority open concepts to set aside until the rest fits (never
the highest-priority one). When nothing can be set aside, or setting aside every other topic
still leaves a gap, the shortfall is `unavoidable`: the proposal is then the largest valid
step (the most minutes, or every other topic) and the plan says so.
"""

from __future__ import annotations

import math

from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_models import DeadlineRisk, RiskProposal

UNCOVERED_STATES = frozenset({"untested", "needs_work", "relearning"})
MAX_EXTRA_PER_DAY = 60
ROUND_TO = 5


def open_concepts(ctx: CourseContext) -> list[str]:
    """Active concepts not yet secured, highest priority first."""
    pending = [
        c for c in ctx.concepts if ctx.active(c) and ctx.concept_state(c) in UNCOVERED_STATES
    ]
    return sorted(pending, key=lambda c: (-ctx.weight(c), ctx.rank(c)))


def concept_minutes(ctx: CourseContext, concept_id: str, minutes: int) -> int:
    rate = ctx.finish_rate
    if rate and minutes:
        return math.ceil(minutes / rate)
    return ctx.learn_cost(concept_id)


def deadline_risk(ctx: CourseContext, minutes: int) -> DeadlineRisk | None:
    days = ctx.cal.days_remaining
    if ctx.cal.status != "active" or not days:
        return None
    pending = open_concepts(ctx)
    costs = {c: concept_minutes(ctx, c, minutes) for c in pending}
    # Topics already started still consume time for outstanding delayed checks.
    outstanding = 0
    for c, track in ctx.state.concepts.items():
        if c in ctx.concepts and ctx.active(c) and track.state in ("supported", "independent_once"):
            one = min((ctx.attempt_minutes(i) for i in ctx.concept_items(c)), default=0)
            outstanding += (2 - track.delayed_passes) * one
    needed = sum(costs.values()) + outstanding
    capacity = minutes * days
    if needed <= capacity:
        return None
    short = needed - capacity
    extra = ROUND_TO * math.ceil(short / days / ROUND_TO)
    if extra <= MAX_EXTRA_PER_DAY:
        proposal = RiskProposal(kind="add_minutes", minutes_per_day=extra)
        return DeadlineRisk(needed_minutes=needed, capacity_minutes=capacity, proposal=proposal)
    dropped: list[str] = []
    freed = 0
    protected = {
        p for c in ctx.concepts if ctx.active(c) and c not in costs for p in ctx.ancestors(c)
    }
    for concept_id in reversed(pending[1:]):  # the top topic is never set aside
        if freed >= short:
            break
        if concept_id in protected:
            continue
        dropped.append(concept_id)
        freed += costs[concept_id]
    if dropped:
        proposal = RiskProposal(kind="deprioritise", concept_ids=sorted(dropped))
    else:  # one topic left: the most time we propose is the only valid step
        proposal = RiskProposal(kind="add_minutes", minutes_per_day=MAX_EXTRA_PER_DAY)
    return DeadlineRisk(
        needed_minutes=needed,
        capacity_minutes=capacity,
        proposal=proposal,
        unavoidable=freed < short if dropped else short > MAX_EXTRA_PER_DAY * days,
    )
