"""Queue mechanics for one course: resume, due reviews, share-based alternation, interleaving."""

from __future__ import annotations

from collections import deque

from lecturepilot.study.items import Item
from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_pace import correction_minutes
from lecturepilot.study.plan_due import RULE_PRIORITY
from lecturepilot.study.plan_models import (
    DisplacedEntry,
    FamilySchedule,
    NeedsProblem,
    PlanEntry,
)
from lecturepilot.study.plan_probes import ProbePlan
from lecturepilot.study.plan_reserve import choose_review
from lecturepilot.study.workflow import SET_MODES, workflow_stage

QUEUE_ORDER = ("due", "new", "mixed")
REPORT_DISPLACED = frozenset({"due", "new"})  # unpicked mixed items are optional fill


# Exam and worksheet attempts are resumed as their set (the API lists open sets), never
# one item at a time: answering one alone would reveal its solution mid-exam.


def unfinished_entries(ctx: CourseContext) -> list[PlanEntry]:
    """Answered practice whose next step is still the learner's (rate, reveal, self-mark or
    correct): resumed by attempt id with that `stage`, before anything new."""
    entries = []
    for attempt in sorted(ctx.state.committed(), key=lambda a: (a.committed_at, a.attempt_id)):
        item = ctx.knowledge.item_revision(attempt.item_id, attempt.item_revision)
        stage = workflow_stage(attempt, item)
        if stage is None or item is None:
            continue
        entries.append(
            PlanEntry(
                course_id=ctx.course_id,
                kind="resume",
                mode=attempt.mode,
                item_ids=[item.id],
                attempt_ids=[attempt.attempt_id],
                concept_ids=list(item.concept_ids),
                family_id=item.family_id,
                est_minutes=correction_minutes(ctx.est(item)) if stage == "correct" else 2,
                hide_method_title=attempt.mode in ("review", "mixed"),
                variant=attempt.variant,
                stage=stage,
                reason=f"Finish the attempt you answered: next step {stage.replace('_', ' ')}",
            )
        )
    return entries


def resume_entries(ctx: CourseContext, messages: list[str]) -> list[PlanEntry]:
    entries = unfinished_entries(ctx)
    for attempt in sorted(ctx.state.open_attempts(), key=lambda a: (a.issued_at, a.attempt_id)):
        if attempt.mode in SET_MODES:
            continue
        item = ctx.items.get(attempt.item_id)
        resumable = item is not None and item.revision == attempt.item_revision
        if resumable and item.status != "active":
            resumable = item.status == "sealed" and attempt.mode == "sealed_mock"
        if not resumable or ctx.state.is_flagged(attempt.item_id, attempt.item_revision):
            messages.append(
                "An open attempt cannot be resumed: its problem was revised or withdrawn."
            )
            continue
        started = ctx.cal.local_date(attempt.issued_at).isoformat()
        entries.append(
            PlanEntry(
                course_id=ctx.course_id,
                kind="resume",
                mode=attempt.mode,
                item_ids=[item.id],
                attempt_ids=[attempt.attempt_id],
                concept_ids=list(item.concept_ids),
                family_id=item.family_id,
                est_minutes=ctx.attempt_minutes(item),
                hide_method_title=attempt.mode
                in ("review", "mixed", "worksheet", "mock", "sealed_mock"),
                variant=attempt.variant,
                reason=f"Resume the attempt you started on {started} before anything new",
            )
        )
    return entries


def due_entries(
    ctx: CourseContext,
    schedules: list[FamilySchedule],
    probes: ProbePlan,
    messages: list[str],
    needs: list[NeedsProblem],
    exclude: set[str],
) -> list[PlanEntry]:
    """Due reviews, most urgent first. Overdue days age a review's rule priority, so a long
    overdue success eventually outranks a recurring fresh failure."""
    today = ctx.cal.today
    due = [s for s in schedules if s.due_on is not None and s.due_on <= today]
    due.sort(
        key=lambda s: (
            RULE_PRIORITY[s.rule] - (today - s.due_on).days,
            s.due_on,
            -max((ctx.weight(c) for c in s.concept_ids), default=0.0),
            s.family_id,
        )
    )
    probed = {c: e for e in probes.entries for c in e.concept_ids}
    entries = []
    checked = ctx.touched_today()  # one check per concept per day
    for schedule in due:
        rehearsal = schedule.actual_gap_days == 0  # exam tomorrow: no delay is possible
        if not rehearsal and schedule.concept_ids and set(schedule.concept_ids) <= checked:
            continue
        held = [c for c in schedule.concept_ids if c in probes.holds]
        if held:
            messages.append(probes.holds[held[0]])
            continue
        if schedule.earliest_at is not None and schedule.earliest_at > ctx.cal.now:
            opens = schedule.earliest_at.astimezone(ctx.cal.tz).strftime("%H:%M")
            titles = ", ".join(ctx.concepts[c].title for c in schedule.concept_ids if c in
                               ctx.concepts)  # fmt: skip
            messages.append(f"The check on '{titles}' counts from {opens} (one sleep after "
                            "the last step).")  # fmt: skip
            continue
        same_day = schedule.actual_gap_days == 0
        choice = choose_review(ctx, schedule, exclude, require_fresh=same_day)
        if choice is None:
            covering = [probed[c] for c in schedule.concept_ids if c in probed]
            if same_day and covering:
                messages.append("Today's prerequisite check also serves as a same-day rehearsal.")
                continue
            needs.append(
                NeedsProblem(
                    concept_id=schedule.concept_ids[0] if schedule.concept_ids else "",
                    family_id=schedule.family_id,
                    reason="No fresh problem left for a same-day rehearsal: needs another problem"
                    if same_day
                    else "No usable problem left for this review: needs another problem",
                )
            )
            continue
        item, fresh = choice
        exclude.add(item.id)
        if not fresh:
            needs.append(
                NeedsProblem(
                    concept_id=schedule.concept_ids[0] if schedule.concept_ids else "",
                    family_id=schedule.family_id,
                    reason="No fresh problem left in this family: needs another problem",
                )
            )
        entries.append(review_entry(ctx, schedule, item, fresh))
        checked.update(schedule.concept_ids)
    return entries


def review_entry(
    ctx: CourseContext, schedule: FamilySchedule, item: Item, fresh: bool, pulled: bool = False
) -> PlanEntry:
    note = (
        "fresh sibling problem"
        if item.family_id == schedule.family_id
        else f"fresh problem from family {item.family_id}"
    )
    if not fresh:
        note = "repeat of a seen problem (no independent credit)"
    overdue = max(0, (ctx.cal.today - schedule.due_on).days) if schedule.due_on else 0
    late = f"; {overdue} day(s) overdue" if overdue > 0 else ""
    early = "; offered early, the minimum delay has passed" if pulled else ""
    return PlanEntry(
        course_id=ctx.course_id,
        kind="review",
        mode="review",
        item_ids=[item.id],
        concept_ids=list(item.concept_ids),
        family_id=schedule.family_id,
        est_minutes=ctx.attempt_minutes(item),
        hide_method_title=True,
        variant=schedule.variant if item.form == "mcq" else "standard",
        due_on=schedule.due_on,
        overdue_days=overdue,
        check_phase=schedule.phase,
        mastery_step=schedule.mastery_step,
        pulled_forward=pulled,
        reason=f"{schedule.reason}{late}{early} - {note}",
    )


def fill(
    queues: dict[str, list[PlanEntry]],
    available: int,
    shares: dict[str, float],
    taken: set[str],
    history: dict[str, int] | None = None,
    caps: dict[str, int] | None = None,
) -> tuple[list[PlanEntry], list[DisplacedEntry]]:
    """Alternate queues by share deficit so neither due nor new work starves. The deficit
    counts the last week's committed minutes per queue (`history`), so a day that only fits
    one task does not hand it to the same queue every day. `caps` bound a queue's minutes.
    Entries that do not fit the remaining minutes are displaced explicitly."""
    pending = {name: deque(queues.get(name, [])) for name in QUEUE_ORDER}
    spent = dict.fromkeys(QUEUE_ORDER, 0)
    past = {name: (history or {}).get(name, 0) for name in QUEUE_ORDER}
    selected: list[PlanEntry] = []
    displaced: list[DisplacedEntry] = []
    while any(pending.values()):
        active = [name for name in QUEUE_ORDER if pending[name]]
        share_sum = sum(shares.get(n, 0.0) for n in active)
        total = sum(spent.values()) + sum(past[n] for n in active) + 1

        def deficit(name: str) -> float:
            share = shares.get(name, 0.0) / share_sum if share_sum else 1 / len(active)
            return share * total - spent[name] - past[name]

        name = max(active, key=lambda n: (deficit(n), -QUEUE_ORDER.index(n)))
        entry = pending[name].popleft()
        if set(entry.item_ids) & taken:
            if name in REPORT_DISPLACED:
                displaced.append(
                    DisplacedEntry(entry=entry, reason="Its problem is already planned today")
                )
            continue
        cap = (caps or {}).get(name)
        fits = entry.est_minutes <= available - sum(spent.values())
        if fits and (cap is None or spent[name] + entry.est_minutes <= cap):
            selected.append(entry)
            spent[name] += entry.est_minutes
            taken.update(entry.item_ids)
        elif name in REPORT_DISPLACED:
            reason = "Does not fit today's remaining minutes"
            if fits:
                reason = f"Last study day: new material is capped at {cap} min"
            displaced.append(DisplacedEntry(entry=entry, reason=reason))
    return selected, displaced


def interleave(ctx: CourseContext, entries: list[PlanEntry]) -> list[PlanEntry]:
    """Reorder review/mixed slots so consecutive problems switch concept, placing confusable
    concepts next to each other; learn blocks keep their slots (first acquisition blocked)."""
    slots = [i for i, e in enumerate(entries) if e.kind in ("review", "mixed")]
    pool = [entries[i] for i in slots]
    ordered: list[PlanEntry] = []
    while pool:
        prev = set(ordered[-1].concept_ids) if ordered else set()
        confusable = set().union(*(ctx.knowledge.confusable(c) for c in prev)) if prev else set()

        def rank(entry: PlanEntry) -> int:
            concepts = set(entry.concept_ids)
            if concepts & prev:
                return 2
            return 0 if concepts & confusable else 1

        best = min(range(len(pool)), key=lambda i: (rank(pool[i]), i))
        ordered.append(pool.pop(best))
    result = list(entries)
    for slot, entry in zip(slots, ordered):
        result[slot] = entry
    return result
