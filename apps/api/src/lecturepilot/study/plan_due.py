"""Due rules per item family (spec §4). All gaps are labelled heuristics.

- failure or high-confidence error -> next day
- low-confidence correct MCQ -> next day, revisited without choices
- an unverified, disputed or assisted result -> next day; only a self-mark that is the sole
  verdict, unaided and ticks exactly the rubric gets the success gap
- assisted low-confidence MCQ -> next day, without choices
- success -> by phase (`plan_gaps`): mastery checks after one sleep, then maintenance spacing
- a placement probe that did not test its topic out schedules nothing: the topic is taught
  first (`plan_new_work`), and the taught attempt starts its schedule
- every concept with any pass gets one retrieval in [exam - 3 d, exam - 1 d]
- never past the exam: clip to the last study day and record the actual gap
"""

from __future__ import annotations

from datetime import date, timedelta

from lecturepilot.study.items import Item
from lecturepilot.study.learner_state import AttemptRecord
from lecturepilot.study.plan_calendar import FINAL_WINDOW
from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_gaps import Success, success
from lecturepilot.study.plan_models import FamilySchedule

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
    for record in ctx.evidence_attempts:
        if record.plan_mode == "placement" and not record.tested_out:
            continue  # a placement miss means "teach this": the lesson comes, not a re-test
        if not ctx.acquired.issuperset(record.concept_ids):
            continue  # an untaught mock or probe miss belongs in acquisition
        usable = ctx.family_items(record.family_id) if record.family_id else []
        usable = usable or [i for c in record.concept_ids for i in ctx.concept_items(c)]
        if record.family_id and usable:
            by_family.setdefault(record.family_id, []).append(record)
    schedules = [_schedule(ctx, fid, records[-1]) for fid, records in sorted(by_family.items())]
    return schedules + _final_window(ctx, schedules)


def _schedule(ctx: CourseContext, family_id: str, last: AttemptRecord) -> FamilySchedule:
    cal = ctx.cal
    day = cal.local_date(last.committed_at)
    item = ctx.knowledge.item_revision(last.item_id, last.item_revision)
    rule, gap, variant, why, won = _rule(ctx, last, item, day)
    due = won.due_on if won is not None else day + timedelta(days=gap)
    due = max(due, day + timedelta(days=1))  # a check owed is never back on the same day
    clipped = False
    last_day = cal.last_study_day
    if last_day is not None and due > last_day:
        due, clipped = last_day, True
        why += f"; clipped to the last study day ({last_day.isoformat()})"
    actual: int | None = (due - day).days
    if actual is not None and actual <= 0:  # only by clipping: the exam is tomorrow
        if last_day is not None and day > last_day:
            due, actual = None, None
            why += "; no study day left before the exam"
        elif any(ctx.fresh(i.id) for c in last.concept_ids for i in ctx.concept_items(c)):
            due, actual = day, 0
            why += "; same-day rehearsal on a fresh problem (exam eve: no delay possible)"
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
        phase=won.phase if won else None,
        mastery_step=won.step if won else None,
        earliest_at=won.earliest_at if won else None,
        multiplier=won.multiplier if won else 1.0,
        reason=why,
    )


def _rule(
    ctx: CourseContext, last: AttemptRecord, item: Item | None, day: date
) -> tuple[str, int, str, str, Success | None]:
    on = f"on {day.isoformat()}"
    if last.outcome in ("failed", "partial"):
        what = "could not start" if last.could_not_start else last.outcome
        if (last.confidence or 0) >= 3:
            return (
                "high_confidence_error",
                1,
                "standard",
                (f"High-confidence error {on} ({what}): next-day check (heuristic)"),
                None,
            )
        return (
            "failure",
            1,
            "standard",
            f"Not yet correct {on} ({what}): next-day retry (heuristic)",
            None,
        )
    if last.outcome == "unverified":
        rubric = item.private.criterion_ids() if item else frozenset()
        self_only = last.unverified_reason == "self-marked only" and not last.assisted
        if (
            self_only
            and rubric
            and last.self_marked is not None
            and set(last.self_marked) == rubric
        ):
            won = success(ctx, list(last.concept_ids), day)
            return (
                "self_marked_success",
                won.gap,
                "standard",
                f"Self-marked correct {on} (no grade yet); {won.text}",
                won,
            )
        return (
            "unverified",
            1,
            "standard",
            (f"Grade unverified {on} ({last.unverified_reason}): next-day check (heuristic)"),
            None,
        )
    low_confidence_mcq = item is not None and item.form == "mcq" and (last.confidence or 4) <= 2
    if last.assisted:
        return (
            "assisted_success",
            1,
            "without_choices" if low_confidence_mcq else "standard",
            (f"Correct with help {on}: next-day unaided attempt (heuristic)"),
            None,
        )
    if low_confidence_mcq:
        return (
            "low_confidence_mcq",
            1,
            "without_choices",
            (f"Low-confidence correct choice {on}: revisit without choices next day (heuristic)"),
            None,
        )
    won = success(ctx, list(last.concept_ids), day)
    return "success", won.gap, "standard", f"Correct {on}; {won.text}", won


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
            for a in ctx.evidence_attempts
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
