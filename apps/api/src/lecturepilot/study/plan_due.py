"""Due rules per item family (spec §4). All gaps are labelled heuristics.

- failure or high-confidence error -> next day
- low-confidence correct MCQ -> next day, revisited without choices
- assisted success or an unverified grade -> next day (self-marked full success: success gap)
- success -> max(1 day, round(0.2 x study days remaining)), near-uniform, no expansion
- every concept with any pass gets one retrieval in [exam - 3 d, exam - 1 d]
- never past the exam: clip to the last study day and record the actual gap
"""

from __future__ import annotations

from datetime import date, timedelta

from lecturepilot.study.items import Item
from lecturepilot.study.learner_state import AttemptRecord
from lecturepilot.study.plan_calendar import FINAL_WINDOW, round_half_up
from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_models import FamilySchedule

SUCCESS_RATIO = 0.2
RULE_PRIORITY = {
    "failure": 0,
    "high_confidence_error": 0,
    "unverified": 1,
    "assisted_success": 1,
    "low_confidence_mcq": 1,
    "final_window": 2,
    "self_marked_success": 3,
    "success": 3,
}


def family_schedules(ctx: CourseContext) -> list[FamilySchedule]:
    by_family: dict[str, list[AttemptRecord]] = {}
    for record in ctx.state.committed():
        if record.family_id and ctx.family_items(record.family_id):
            by_family.setdefault(record.family_id, []).append(record)
    schedules = [_schedule(ctx, fid, records[-1]) for fid, records in sorted(by_family.items())]
    return schedules + _final_window(ctx, schedules)


def _schedule(ctx: CourseContext, family_id: str, last: AttemptRecord) -> FamilySchedule:
    cal = ctx.cal
    day = cal.local_date(last.committed_at)
    item = ctx.knowledge.item_revision(last.item_id, last.item_revision)
    rule, gap, variant, why = _rule(ctx, last, item, day)
    due = day + timedelta(days=gap)
    clipped = False
    last_day = cal.last_study_day
    if last_day is not None and due > last_day:
        due, clipped = last_day, True
        why += f"; clipped to the last study day ({last_day.isoformat()})"
    actual: int | None = (due - day).days
    if actual is not None and actual <= 0:
        if any(ctx.fresh(i.id) for i in ctx.family_items(family_id)):
            due, actual = day, 0
            why += "; same-day rehearsal on a fresh sibling (no delay possible before the exam)"
        else:
            due, actual = None, None
            why += "; no study day left before the exam"
    elif clipped:
        why += f", actual gap {actual} day(s)"
    return FamilySchedule(
        family_id=family_id,
        concept_ids=list(last.concept_ids),
        rule=rule,
        last_attempt_id=last.attempt_id,
        due_on=due,
        intended_gap_days=gap,
        actual_gap_days=actual,
        clipped=clipped,
        variant=variant,
        reason=why,
    )


def _rule(
    ctx: CourseContext, last: AttemptRecord, item: Item | None, day: date
) -> tuple[str, int, str, str]:
    on = f"on {day.isoformat()}"
    if last.outcome in ("failed", "partial"):
        what = "could not start" if last.could_not_start else last.outcome
        if (last.confidence or 0) >= 3:
            return (
                "high_confidence_error",
                1,
                "standard",
                (f"High-confidence error {on} ({what}): next-day check (heuristic)"),
            )
        return (
            "failure",
            1,
            "standard",
            f"Not yet correct {on} ({what}): next-day retry (heuristic)",
        )
    if last.outcome == "unverified":
        rubric = item.private.criterion_ids() if item else frozenset()
        if rubric and last.self_marked is not None and rubric <= set(last.self_marked):
            gap, text = _success_gap(ctx, day)
            return (
                "self_marked_success",
                gap,
                "standard",
                (f"Self-marked correct {on} (grade unverified: {last.unverified_reason}); {text}"),
            )
        return (
            "unverified",
            1,
            "standard",
            (f"Grade unverified {on} ({last.unverified_reason}): next-day check (heuristic)"),
        )
    if last.assisted:
        return (
            "assisted_success",
            1,
            "standard",
            (f"Correct with help {on}: next-day unaided attempt (heuristic)"),
        )
    if item is not None and item.form == "mcq" and (last.confidence or 4) <= 2:
        return (
            "low_confidence_mcq",
            1,
            "without_choices",
            (f"Low-confidence correct choice {on}: revisit without choices next day (heuristic)"),
        )
    gap, text = _success_gap(ctx, day)
    return "success", gap, "standard", f"Correct {on}; {text}"


def _success_gap(ctx: CourseContext, day: date) -> tuple[int, str]:
    remaining = ctx.cal.days_remaining_on(day)
    gap = max(1, round_half_up(SUCCESS_RATIO * remaining))
    basis = "study days left" if ctx.cal.exam_date else "day horizon (no exam date)"
    return gap, (
        f"next check after max(1, round(0.2 x {remaining} {basis})) = {gap} day(s) "
        "(near-uniform spacing heuristic)"
    )


def _final_window(ctx: CourseContext, schedules: list[FamilySchedule]) -> list[FamilySchedule]:
    cal = ctx.cal
    span = cal.window(FINAL_WINDOW)
    if span is None or not cal.in_window(FINAL_WINDOW):
        return []
    due_concepts = {
        cid for s in schedules if s.due_on and s.due_on <= cal.today for cid in s.concept_ids
    }
    out = []
    for concept_id in sorted(ctx.concepts):
        track = ctx.state.concepts.get(concept_id)
        if track is None or not track.ever_passed or concept_id in due_concepts:
            continue
        if any(
            concept_id in a.concept_ids and cal.local_date(a.committed_at) >= span[0]
            for a in ctx.state.committed()
        ):
            continue
        family = _final_family(ctx, concept_id)
        if family is None:
            continue
        out.append(
            FamilySchedule(
                family_id=family,
                concept_ids=[concept_id],
                rule="final_window",
                last_attempt_id=None,
                due_on=cal.today,
                intended_gap_days=None,
                actual_gap_days=None,
                reason=(
                    f"Final retrieval before the exam ({span[0].isoformat()} to "
                    f"{span[1].isoformat()}) for a concept you have passed (heuristic)"
                ),
            )
        )
    return out


def _final_family(ctx: CourseContext, concept_id: str) -> str | None:
    families = sorted({i.family_id for i in ctx.concept_items(concept_id)})
    ranked = sorted(
        families,
        key=lambda f: (not any(ctx.fresh(i.id) for i in ctx.family_items(f)), f),
    )
    return ranked[0] if ranked else None


def choose_review_item(
    ctx: CourseContext, family_id: str, variant: str, exclude: set[str]
) -> tuple[Item, bool] | None:
    """Prefer a fresh sibling (authentic, applied, short); else the least recently tried item."""
    items = [
        i for i in ctx.family_items(family_id) if i.id not in ctx.open_items and i.id not in exclude
    ]
    fresh = [i for i in items if ctx.fresh(i.id)]
    if fresh:
        fresh.sort(
            key=lambda i: (
                variant == "without_choices" and i.form == "mcq",
                not i.authentic,
                not i.applied,
                i.est_minutes,
                i.id,
            )
        )
        return fresh[0], True
    if not items:
        return None
    items.sort(key=lambda i: (ctx.last_attempt_at(i.id) or ctx.state.as_of, i.id))
    return items[0], False
