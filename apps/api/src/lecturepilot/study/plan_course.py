"""Assemble one course's plan for today within its allocated minutes (spec §4 ordering)."""

from __future__ import annotations

from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_due import family_schedules
from lecturepilot.study.plan_endgame import error_review, exam_after, mixed_entries
from lecturepilot.study.plan_models import (
    CoursePlan,
    DisplacedEntry,
    FamilySchedule,
    NeedsProblem,
    PlanEntry,
    PlanNote,
    UncoveredTopic,
    note,
)
from lecturepilot.study.plan_pace import finish_pace
from lecturepilot.study.plan_core import PASS_SHARE, core_concepts, core_secured, pass_first
from lecturepilot.study.plan_new_work import learn_entries, new_work_priority
from lecturepilot.study.plan_placement import alternate, placement_entries, placement_misses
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
    resumes: list[PlanEntry], funded: int, messages: list[PlanNote]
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
            messages.append(note("open_attempt_over_budget", minutes=entry.est_minutes))
    return entries, pending


def plan_course(ctx: CourseContext, minutes: int, paused: bool = False) -> CoursePlan:
    """`paused`: the learner pinned this course to 0 minutes. Nothing new is offered, not
    even beyond today's minutes; open attempts stay resumable (pending)."""
    messages: list[PlanNote] = []
    needs: list[NeedsProblem] = []
    plan = _Builder(ctx, minutes, messages, needs)
    if not ctx.cal.can_study:
        messages.append(note(ctx.cal.status))  # exam_today | exam_passed
        return plan.build("none", [], [], [], [], 0)
    if paused:
        messages.append(note("course_paused"))
        resumes = resume_entries(ctx, messages)
        return plan.build(ctx.cal.phase, [], [], resumes, family_schedules(ctx), 0)
    spent = ctx.spent_today()
    funded = max(0, minutes - spent)
    if spent:
        messages.append(note("spent_today", spent=spent, left=funded, minutes=minutes))
    schedules = family_schedules(ctx)
    entries, pending = _fund_resumes(resume_entries(ctx, messages), funded, messages)
    taken = {i for e in [*entries, *pending] for i in e.item_ids}
    used = sum(e.est_minutes for e in entries)

    sealed, notes = sealed_paper(ctx, funded - used)
    messages += notes
    deferred: list[PlanEntry] = []  # waits silently beyond today's minutes (keep going)
    if sealed is not None:  # its time is fixed by the paper
        entries.append(sealed)
        used += sealed.est_minutes
        taken.update(sealed.item_ids)

    back = reentry(ctx) if sealed is None else None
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
    warmed = {c for e in [*entries, *deferred] if e.kind == "reentry" for c in e.concept_ids}
    due = [e for e in due if not set(e.concept_ids) & warmed]
    remaining = max(0, funded - used)
    due, late = cap_catch_up(due, remaining)
    deferred += late
    held = _held(ctx, schedules)
    exam = None if sealed or back else exam_after(ctx, due, remaining, queue_taken, held)
    if exam is not None:
        entries.append(exam)
        used, remaining = used + exam.est_minutes, remaining - exam.est_minutes
        taken.update(exam.item_ids)
        queue_taken.update(exam.item_ids)
    # One reservation across every queue: planned, deferred and sleep-held checks own their
    # concepts, so no other queue practises them today.
    busy = {c for e in [*entries, *due, *deferred] for c in e.concept_ids} | held
    early = pull_forward(ctx, schedules, queue_taken, busy)
    placement = placement_entries(ctx, queue_taken) if sealed is None else []
    probed = {c for e in placement for c in e.concept_ids}
    learn, blocked = learn_entries(ctx, needs, queue_taken, probed)
    learn, later = _pass_first(ctx, minutes, learn, messages)
    busy |= {c for e in early for c in e.concept_ids}
    mixed = mixed_entries(ctx, queue_taken, busy)
    queues = {
        "due": due,
        "new": probes.entries + alternate(placement, learn, placement_misses(ctx)),
        "mixed": mixed,
    }
    caps = {"new": int(FINAL_DAY_NEW_SHARE * remaining)} if ctx.cal.final_day else None
    shares = _shares(ctx)
    chosen, displaced = fill(queues, remaining, shares, taken, ctx.recent_minutes(), caps)
    entries += interleave(ctx, chosen)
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
    # Pass first: outside the core only fills what is left once no core topic waits.
    core_waiting = (set(blocked) | probed) & core_concepts(ctx)
    for entry in later:
        if entry.est_minutes <= spare and not ctx.cal.final_day and not core_waiting:
            entries.append(entry)
            spare -= entry.est_minutes
        else:
            deferred.append(entry)
    for entry in probes.entries:
        if any(d.entry is entry for d in displaced):
            waiting = [ctx.concepts[c].title for c in probes.served[entry.concept_ids[0]]]
            title = ctx.concepts[entry.concept_ids[0]].title
            messages.append(note("probe_did_not_fit", title=title, waiting=waiting))
    if ctx.cal.final_day:
        messages.append(note("last_study_day"))
    if displaced:
        n_due = sum(d.entry.kind == "review" for d in displaced)
        due_min = sum(d.entry.est_minutes for d in displaced if d.entry.kind == "review")
        n_new = len(displaced) - n_due
        new_min = sum(d.entry.est_minutes for d in displaced) - due_min
        messages.append(
            note("triage", minutes=funded, reviews=n_due, review_minutes=due_min,
                 others=n_new, other_minutes=new_min)
        )  # fmt: skip
    phase = ctx.cal.phase
    plan.more = _more(displaced, deferred)
    return plan.build(phase, entries, displaced, pending, schedules, spent, blocked, shares)


def _pass_first(
    ctx: CourseContext, minutes: int, learn: list[PlanEntry], messages: list[PlanNote]
) -> tuple[list[PlanEntry], list[PlanEntry]]:
    """(new-work queue, held back): short of time, new topics outside the core leave the
    queue while the core is not secured; they fill only what is left of the day."""
    if not pass_first(ctx, minutes):
        return learn, []
    core = core_concepts(ctx)
    inside = [e for e in learn if set(e.concept_ids) & core]
    outside = [e for e in learn if not set(e.concept_ids) & core]
    if not outside:
        return learn, []
    messages.append(
        note("pass_first", secured=round(100 * core_secured(ctx)), share=round(100 * PASS_SHARE),
             core=len(core), waiting=len(outside))
    )  # fmt: skip
    return inside, outside


def _held(ctx: CourseContext, schedules: list[FamilySchedule]) -> set[str]:
    """Concepts with a check owed today or waiting for its night's sleep."""
    return {
        c
        for s in schedules
        if (s.due_on is not None and s.due_on <= ctx.cal.today)
        or (s.earliest_at is not None and s.earliest_at > ctx.cal.now)
        for c in s.concept_ids
    }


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
            basis = "observed_pace" if finish_pace(ctx.state, ctx.cal.tz) else "estimate"
            self.messages.append(
                note("topics_at_risk", count=len(at_risk), basis=basis,
                     titles=[u.title for u in at_risk], concept_ids=[u.concept_id for u in
                     at_risk])
            )  # fmt: skip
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
            reason = note("waiting_prerequisites", concept_ids=missing or concept.prerequisites)
        elif not items:
            reason = note("no_problem")
        else:
            reason = note("not_reached_today")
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
