"""Re-entry after a break (heuristic): back after `REENTRY_DAYS` or more days without study,
the day starts with a short uncued recall of the most decayed passed concepts, ranked by
exam weight x days since their last pass. The results update the evidence like any review, so
the rest of the plan rebuilds from them on the next refresh, not from the stale queue."""

from __future__ import annotations

from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_models import FamilySchedule, PlanEntry, Reentry
from lecturepilot.study.plan_reserve import choose_review

REENTRY_DAYS = 3
REENTRY_CHECKS = 3


def reentry(ctx: CourseContext) -> Reentry | None:
    cal = ctx.cal
    before = [a for a in ctx.evidence_attempts if cal.local_date(a.committed_at) < cal.today]
    if not before:
        return None
    last = max(cal.local_date(a.committed_at) for a in before)
    away = (cal.today - last).days - 1  # whole days without study
    if away < REENTRY_DAYS:
        return None
    passed = []  # ranked by passes before today, so the choice holds all day
    for c, track in ctx.state.concepts.items():
        days = [cal.local_date(o.ts) for o in track.history if o.passed]
        days = [d for d in days if d < cal.today]
        if days and c in ctx.concepts and ctx.concept_items(c):
            passed.append((ctx.weight(c) * (cal.today - max(days)).days, c))
    chosen = [c for _, c in sorted(passed, key=lambda p: (-p[0], p[1]))[:REENTRY_CHECKS]]
    if not chosen:
        return None
    today = {c for a in ctx.evidence_attempts if cal.local_date(a.committed_at) == cal.today
             for c in a.concept_ids}  # fmt: skip
    return Reentry(
        days_away=away,
        concept_ids=chosen,
        remaining=[c for c in chosen if c not in today],
    )


def reentry_entries(ctx: CourseContext, info: Reentry, taken: set[str]) -> list[PlanEntry]:
    entries = []
    for concept_id in info.remaining:
        family = _last_family(ctx, concept_id)
        schedule = FamilySchedule(
            family_id=family,
            concept_ids=[concept_id],
            rule="success",
            last_attempt_id=None,
            due_on=ctx.cal.today,
            intended_gap_days=None,
            actual_gap_days=None,
            reason="",
        )
        choice = choose_review(ctx, schedule, taken, require_fresh=False)
        if choice is None:
            continue
        item, fresh = choice
        taken.add(item.id)
        entries.append(
            PlanEntry(
                course_id=ctx.course_id,
                kind="reentry",
                mode="review",
                item_ids=[item.id],
                concept_ids=list(item.concept_ids),
                family_id=item.family_id,
                est_minutes=ctx.attempt_minutes(item),
                hide_method_title=True,
                reason=f"Back after {info.days_away} days: short uncued recall of a concept "
                f"you passed before ({'fresh' if fresh else 'seen'} problem); the plan "
                "rebuilds from the result (heuristic)",
            )
        )
    return entries


def _last_family(ctx: CourseContext, concept_id: str) -> str:
    passes = [a for a in ctx.evidence_attempts if concept_id in a.concept_ids and a.family_id]
    if passes:
        return passes[-1].family_id or ""
    return ctx.concept_items(concept_id)[0].family_id
