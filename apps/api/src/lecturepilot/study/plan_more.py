"""Beyond today's minutes: the catch-up cap and checks that may be pulled forward (PACE.md).

- Catch-up cap: after missed days, overdue reviews take at most `CATCH_UP_SHARE` of today's
  remaining minutes; the rest wait, unreported as a backlog, and stay available to keep going.
- Pull forward: a check due later counts as soon as its minimum delay holds (`earliest_at`).
  Mastery checks are offered first, then maintenance checks once half their gap has passed.
  Only fresh problems are pulled forward (a repeat earns no credit).
"""

from __future__ import annotations

from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_models import FamilySchedule, PlanEntry
from lecturepilot.study.plan_queues import review_entry
from lecturepilot.study.plan_reserve import choose_review

CATCH_UP_SHARE = 0.5


def cap_catch_up(due: list[PlanEntry], minutes: int) -> tuple[list[PlanEntry], list[PlanEntry]]:
    """(kept, deferred): overdue reviews beyond the catch-up share wait; the most urgent one
    is always kept."""
    cap = int(CATCH_UP_SHARE * minutes)
    overdue = [e for e in due if (e.overdue_days or 0) > 0]
    if sum(e.est_minutes for e in overdue) <= cap:
        return due, []
    kept: list[PlanEntry] = []
    deferred: list[PlanEntry] = []
    used = 0
    for entry in due:
        late = (entry.overdue_days or 0) > 0
        if late and used and used + entry.est_minutes > cap:  # the most urgent always stays
            deferred.append(entry)
            continue
        used += entry.est_minutes if late else 0
        kept.append(entry)
    return kept, deferred


def pull_forward(
    ctx: CourseContext, schedules: list[FamilySchedule], taken: set[str], busy: set[str]
) -> list[PlanEntry]:
    """Checks due after today whose minimum delay already holds, mastery first, soonest due
    first; one per concept, skipping concepts already planned today."""
    now = ctx.cal.now
    ready = [
        s
        for s in schedules
        if s.phase is not None
        and s.due_on is not None
        and s.due_on > ctx.cal.today
        and s.earliest_at is not None
        and s.earliest_at <= now
    ]
    ready.sort(key=lambda s: (s.phase != "mastery", s.due_on, s.family_id))
    entries: list[PlanEntry] = []
    seen = set(busy)
    for schedule in ready:
        if set(schedule.concept_ids) & seen:
            continue
        choice = choose_review(ctx, schedule, taken, require_fresh=True)
        if choice is None:
            continue
        item, _ = choice
        taken.add(item.id)
        seen.update(schedule.concept_ids)
        entries.append(review_entry(ctx, schedule, item, True, pulled=True))
    return entries
