"""Assemble one course's plan for today within its allocated minutes (spec §4 ordering)."""

from __future__ import annotations

from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_due import family_schedules
from lecturepilot.study.plan_endgame import error_review, mixed_entries, mock_exam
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
    placement_active,
    placement_entries,
)
from lecturepilot.study.plan_more import cap_catch_up, pull_forward
from lecturepilot.study.plan_probes import probe_plan
from lecturepilot.study.plan_queues import due_entries, fill, interleave, resume_entries
from lecturepilot.study.plan_reentry import reentry, reentry_entries
from lecturepilot.study.plan_risk import UNCOVERED_STATES, concept_minutes, deadline_risk
from lecturepilot.study.plan_sealed import sealed_paper

FINAL_DAY_NEW_SHARE = 0.2


def _shares(ctx: CourseContext) -> dict[str, float]:
    mixed = ctx.cal.mixed_share
    rest = 1 - mixed
    if ctx.cal.final_day:
        return {"due": 1 - FINAL_DAY_NEW_SHARE, "new": FINAL_DAY_NEW_SHARE, "mixed": 0.0}
    new_part = 0.3 if ctx.cal.endgame else 0.5
    return {"due": rest * (1 - new_part), "new": rest * new_part, "mixed": mixed}


def _fund_resumes(
    resumes: list[PlanEntry], funded: int, messages: list[str]
) -> tuple[list[PlanEntry], list[PlanEntry]]:
    """Open attempts come first but spend today's minutes; those beyond them are pending.
    A started sealed paper is the one exception: it is finished under exam conditions."""
    entries: list[PlanEntry] = []
    pending: list[PlanEntry] = []
    left = funded
    for entry in resumes:
        if entry.mode == "sealed_mock" or entry.est_minutes <= left:
            entries.append(entry)
            left -= entry.est_minutes
        else:
            pending.append(entry)
            messages.append(
                f"An open attempt needs {entry.est_minutes} min beyond today's budget: "
                "finish it when you have time."
            )
    return entries, pending


def plan_course(ctx: CourseContext, minutes: int) -> CoursePlan:
    messages: list[str] = []
    needs: list[NeedsProblem] = []
    plan = _Builder(ctx, minutes, messages, needs)
    if not ctx.cal.can_study:
        closed = (
            "Exam is today: no new work planned."
            if ctx.cal.status == "exam_today"
            else ("Exam date has passed: nothing planned.")
        )
        messages.append(closed)
        return plan.build("none", [], [], [], [], 0)
    spent = ctx.spent_today()
    funded = max(0, minutes - spent)
    if spent:
        messages.append(f"About {spent} min already done today; {funded} of {minutes} min left.")
    schedules = family_schedules(ctx)
    entries, pending = _fund_resumes(resume_entries(ctx, messages), funded, messages)
    taken = {i for e in [*entries, *pending] for i in e.item_ids}
    used = sum(e.est_minutes for e in entries)

    sealed, notes = sealed_paper(ctx, funded - used)
    messages += notes
    if sealed is None and placement_active(ctx):
        offered = [e for e in placement_entries(ctx) if not set(e.item_ids) & taken]
        chosen, skipped = fill({"due": offered}, funded - used, {"due": 1.0}, taken)
        messages.append(
            "Placement is optional: skip it to start with worked examples instead."
            + (f" {len(skipped)} more check(s) did not fit today." if skipped else "")
        )
        return plan.build("placement", entries + chosen, [], pending, schedules, spent)

    displaced: list[DisplacedEntry] = []
    deferred: list[PlanEntry] = []  # waits silently beyond today's minutes (keep going)
    fixed = sealed or mock_exam(ctx, funded - used, taken)
    if fixed is not None:
        if fixed.kind == "sealed_mock" or fixed.est_minutes <= funded - used:
            entries.append(fixed)
            used += fixed.est_minutes
            taken.update(fixed.item_ids)
        else:
            displaced.append(DisplacedEntry(entry=fixed, reason="Does not fit today's minutes"))

    back = reentry(ctx) if fixed is None else None
    if back is not None:
        warm = reentry_entries(ctx, back, taken)
        fits, left = [], funded - used
        for entry in warm:
            (fits if entry.est_minutes <= left else deferred).append(entry)
            left -= entry.est_minutes if entry.est_minutes <= left else 0
        entries += fits
        used += sum(e.est_minutes for e in fits)
        plan.reentry = back
    probes = probe_plan(ctx, set(taken), needs)
    messages += probes.messages
    queue_taken = set(taken) | {i for e in probes.entries for i in e.item_ids}
    due = due_entries(ctx, schedules, probes, messages, needs, queue_taken)
    warmed = {c for e in entries if e.kind == "reentry" for c in e.concept_ids}
    due = [e for e in due if not set(e.concept_ids) & warmed]
    remaining = max(0, funded - used)
    due, late = cap_catch_up(due, remaining)
    deferred += late
    busy = {c for e in [*entries, *due, *deferred] for c in e.concept_ids}
    early = pull_forward(ctx, schedules, queue_taken, busy)
    learn, blocked = learn_entries(ctx, needs, queue_taken)
    busy |= {c for e in early for c in e.concept_ids}
    mixed = mixed_entries(ctx, queue_taken, busy)
    queues = {"due": due, "new": probes.entries + learn, "mixed": mixed}
    caps = {"new": int(FINAL_DAY_NEW_SHARE * remaining)} if ctx.cal.final_day else None
    shares = _shares(ctx)
    chosen, overflow = fill(queues, remaining, shares, taken, ctx.recent_minutes(), caps)
    entries += interleave(ctx, chosen)
    displaced += overflow
    recap = error_review(ctx, funded - sum(e.est_minutes for e in entries))
    entries += [recap] if recap else []
    spare = funded - sum(e.est_minutes for e in entries)
    for entry in early:  # mastery checks fill spare minutes; the rest wait for keep going
        if entry.check_phase == "mastery" and entry.est_minutes <= spare:
            entries.append(entry)
            taken.update(entry.item_ids)
            spare -= entry.est_minutes
        else:
            deferred.append(entry)
    for entry in probes.entries:
        if any(d.entry is entry for d in displaced):
            waiting = ", ".join(ctx.concepts[c].title for c in probes.served[entry.concept_ids[0]])
            messages.append(
                f"The prerequisite check on '{ctx.concepts[entry.concept_ids[0]].title}' did not "
                f"fit today's minutes; reviews of {waiting} wait for it."
            )
    if ctx.cal.final_day:
        messages.append("Last study day: review first, keep new material light, sleep well.")
    if displaced:
        n_due = sum(d.entry.kind == "review" for d in displaced)
        due_min = sum(d.entry.est_minutes for d in displaced if d.entry.kind == "review")
        n_new = len(displaced) - n_due
        new_min = sum(d.entry.est_minutes for d in displaced) - due_min
        messages.append(
            f"Triage: today's {funded} min do not fit everything; displaced {n_due} review(s) "
            f"({due_min} min) and {n_new} other task(s) ({new_min} min)."
        )
    phase = ctx.cal.phase
    plan.more = _more(displaced, deferred)
    return plan.build(phase, entries, displaced, pending, schedules, spent, blocked, shares)


def _more(displaced: list[DisplacedEntry], deferred: list[PlanEntry]) -> list[PlanEntry]:
    """Keep going: checks first (re-entry, due, deferred catch-up), then new work, then
    mixed practice and checks pulled forward."""
    pool = [d.entry for d in displaced] + deferred
    order = {"reentry": 0, "review": 1, "probe": 2, "learn": 3, "lesson": 3}
    ranked = sorted(
        enumerate(pool),
        key=lambda p: (order.get(p[1].kind, 4) + (3 if p[1].pulled_forward else 0), p[0]),
    )
    return [entry for _, entry in ranked]


class _Builder:
    def __init__(self, ctx, minutes, messages, needs) -> None:
        self.ctx, self.minutes, self.messages, self.needs = ctx, minutes, messages, needs
        self.more: list[PlanEntry] = []
        self.reentry = None

    def build(self, phase, entries, displaced, pending, schedules, spent, blocked=(), shares=None):
        ctx, minutes = self.ctx, self.minutes
        uncovered = []
        if ctx.cal.can_study:
            uncovered = _uncovered(ctx, entries, list(blocked), minutes, schedules)
        at_risk = [u for u in uncovered if u.at_risk]
        if at_risk:
            weight = sum(u.exam_weight for u in at_risk)
            self.messages.append(
                f"At {minutes} min/day, {len(at_risk)} topic(s) (exam weight {weight:g}) will "
                "not be reached before the exam: " + ", ".join(u.title for u in at_risk)
            )
        unique_needs = {(n.concept_id, n.family_id): n for n in self.needs}
        funded = max(0, minutes - spent) if ctx.cal.can_study else 0
        return CoursePlan(
            course_id=ctx.course_id,
            status=ctx.cal.status,
            phase=phase,
            today=ctx.cal.today,
            days_remaining=ctx.cal.days_remaining,
            minutes=funded,
            planned_minutes=sum(e.est_minutes for e in entries),
            spent_today_minutes=spent,
            mixed_share=(shares or {}).get("mixed", 0.0),
            entries=entries,
            pending=pending,
            displaced=displaced,
            uncovered_topics=uncovered,
            needs_another_problem=sorted(
                unique_needs.values(), key=lambda n: (n.concept_id, n.family_id or "")
            ),
            schedule=sorted(schedules, key=lambda s: (s.due_on is None, s.due_on, s.family_id)),
            messages=self.messages,
            more=self.more,
            reentry=self.reentry,
            deadline_risk=deadline_risk(ctx, minutes) if ctx.cal.can_study else None,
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
        if state not in UNCOVERED_STATES or concept_id in planned or not ctx.active(concept_id):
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
        needed += concept_minutes(ctx, concept_id, minutes)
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
