"""Assemble one course's plan for today within its allocated minutes (spec §4 ordering)."""

from __future__ import annotations

from lecturepilot.study.plan_context import LESSON_MINUTES, CourseContext
from lecturepilot.study.plan_due import family_schedules
from lecturepilot.study.plan_endgame import error_review, mixed_entries, mock_exam, sealed_paper
from lecturepilot.study.plan_models import (
    CoursePlan,
    DisplacedEntry,
    FamilySchedule,
    NeedsProblem,
    PlanEntry,
    UncoveredTopic,
)
from lecturepilot.study.plan_new_work import (
    learn_entries,
    new_work_priority,
    placement_entries,
    probe_entries,
)
from lecturepilot.study.plan_queues import due_entries, fill, interleave, resume_entries

UNCOVERED_STATES = frozenset({"untested", "needs_work", "relearning"})


def _shares(ctx: CourseContext) -> dict[str, float]:
    mixed = ctx.cal.mixed_share
    rest = 1 - mixed
    if ctx.cal.final_day:
        return {"due": 0.8, "new": 0.2, "mixed": 0.0}
    new_part = 0.3 if ctx.cal.endgame else 0.5
    return {"due": rest * (1 - new_part), "new": rest * new_part, "mixed": mixed}


def plan_course(ctx: CourseContext, minutes: int) -> CoursePlan:
    messages: list[str] = []
    needs: list[NeedsProblem] = []
    if not ctx.cal.can_study:
        closed = (
            "Exam is today: no new work planned."
            if ctx.cal.status == "exam_today"
            else ("Exam date has passed: nothing planned.")
        )
        return _plan(ctx, minutes, "none", [], [], [], needs, [], [closed])
    schedules = family_schedules(ctx)
    entries = resume_entries(ctx, messages)
    taken = {i for e in entries for i in e.item_ids}
    used = sum(e.est_minutes for e in entries)

    if not ctx.has_attempts() and not ctx.state.placement_skipped:
        offered = [e for e in placement_entries(ctx) if not set(e.item_ids) & taken]
        chosen, skipped = fill({"due": offered}, minutes - used, {"due": 1.0}, taken)
        messages.append(
            "Placement is optional: skip it to start with worked examples instead."
            + (f" {len(skipped)} more check(s) did not fit today." if skipped else "")
        )
        uncovered = _uncovered(ctx, entries + chosen, [], minutes, schedules)
        return _plan(
            ctx, minutes, "placement", entries + chosen, [], uncovered, needs, schedules, messages
        )

    sealed, notes = sealed_paper(ctx, minutes - used)
    messages += notes
    fixed = [sealed] if sealed else []
    if sealed is None:
        mock = mock_exam(ctx, minutes - used, taken)
        fixed += [mock] if mock else []
    review_errors = error_review(ctx)
    fixed += [review_errors] if review_errors else []
    displaced: list[DisplacedEntry] = []
    for entry in fixed:
        if entry.kind == "sealed_mock" or entry.est_minutes <= minutes - used:
            entries.append(entry)
            used += entry.est_minutes
            if entry.kind != "error_review":  # reviewing past errors spends no fresh problem
                taken.update(entry.item_ids)
        else:
            displaced.append(DisplacedEntry(entry=entry, reason="Does not fit today's minutes"))

    probes, held = probe_entries(ctx, set(taken))
    queue_taken = set(taken) | {i for e in probes for i in e.item_ids}
    due = due_entries(ctx, schedules, held, messages, needs, queue_taken)
    learn, blocked = learn_entries(ctx, needs, queue_taken)
    queue_taken |= {i for e in learn for i in e.item_ids}
    busy = {c for e in [*entries, *due] for c in e.concept_ids}
    mixed = mixed_entries(ctx, queue_taken, busy)
    queues = {"due": due, "new": probes + learn, "mixed": mixed}
    chosen, overflow = fill(queues, max(0, minutes - used), _shares(ctx), taken)
    entries += interleave(ctx, chosen)
    displaced += overflow
    if ctx.cal.final_day:
        messages.append("Last study day: review first, keep new material light, sleep well.")
    if displaced:
        n_due = sum(d.entry.kind == "review" for d in displaced)
        due_min = sum(d.entry.est_minutes for d in displaced if d.entry.kind == "review")
        n_new = len(displaced) - n_due
        new_min = sum(d.entry.est_minutes for d in displaced) - due_min
        messages.append(
            f"Triage: today's {minutes} min do not fit everything; displaced {n_due} review(s) "
            f"({due_min} min) and {n_new} other task(s) ({new_min} min)."
        )
    uncovered = _uncovered(ctx, entries, blocked, minutes, schedules)
    at_risk = [u for u in uncovered if u.at_risk]
    if at_risk:
        weight = sum(u.exam_weight for u in at_risk)
        messages.append(
            f"At {minutes} min/day, {len(at_risk)} topic(s) (exam weight {weight:g}) will not "
            "be reached before the exam: " + ", ".join(u.title for u in at_risk)
        )
    return _plan(
        ctx, minutes, ctx.cal.phase, entries, displaced, uncovered, needs, schedules, messages
    )


def _uncovered(
    ctx: CourseContext,
    entries: list[PlanEntry],
    blocked: list[str],
    minutes: int,
    schedules: list[FamilySchedule],
) -> list[UncoveredTopic]:
    """Concepts without a pass that are neither planned today nor on a due schedule."""
    planned = {c for e in entries for c in e.concept_ids}
    planned |= {c for s in schedules if s.due_on is not None for c in s.concept_ids}
    days = ctx.cal.days_remaining
    capacity = None if days is None else minutes * max(0, days - 1)
    needed = 0
    out = []
    order = sorted(ctx.concepts, key=lambda c: (-new_work_priority(ctx, c), -ctx.weight(c), c))
    for concept_id in order:
        state = ctx.concept_state(concept_id)
        if state not in UNCOVERED_STATES or concept_id in planned:
            continue
        concept = ctx.concepts[concept_id]
        items = ctx.concept_items(concept_id)
        if concept_id in blocked:
            missing = [p for p in concept.prerequisites if p not in planned]
            reason = "Waiting for prerequisite(s): " + ", ".join(missing or concept.prerequisites)
        elif not items:
            reason = "No practice problem yet: needs another problem"
        else:
            reason = "Not reached today"
        needed += min((i.est_minutes for i in items), default=0) * 2 + LESSON_MINUTES
        out.append(
            UncoveredTopic(
                concept_id=concept_id,
                title=concept.title,
                exam_weight=concept.exam_weight,
                state=state,
                reason=reason,
                at_risk=capacity is not None and needed > capacity,
            )
        )
    return out


def _plan(ctx, minutes, phase, entries, displaced, uncovered, needs, schedules, messages):
    unique_needs = {(n.concept_id, n.family_id): n for n in needs}
    return CoursePlan(
        course_id=ctx.course_id,
        status=ctx.cal.status,
        phase=phase,
        today=ctx.cal.today,
        days_remaining=ctx.cal.days_remaining,
        minutes=minutes,
        planned_minutes=sum(e.est_minutes for e in entries),
        mixed_share=ctx.cal.mixed_share,
        entries=entries,
        displaced=displaced,
        uncovered_topics=uncovered,
        needs_another_problem=sorted(
            unique_needs.values(), key=lambda n: (n.concept_id, n.family_id or "")
        ),
        schedule=sorted(schedules, key=lambda s: (s.due_on is None, s.due_on, s.family_id)),
        messages=messages,
    )
