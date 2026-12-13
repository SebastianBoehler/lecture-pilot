"""Queue mechanics for one course: resume, due reviews, share-based alternation, interleaving."""

from __future__ import annotations

from collections import deque

from lecturepilot.study.plan_context import CourseContext, attempt_minutes
from lecturepilot.study.plan_due import RULE_PRIORITY, choose_review_item
from lecturepilot.study.plan_models import (
    DisplacedEntry,
    FamilySchedule,
    NeedsProblem,
    PlanEntry,
)

QUEUE_ORDER = ("due", "new", "mixed")
REPORT_DISPLACED = frozenset({"due", "new"})  # unpicked mixed items are optional fill


def resume_entries(ctx: CourseContext, messages: list[str]) -> list[PlanEntry]:
    entries = []
    for attempt in sorted(ctx.state.open_attempts(), key=lambda a: (a.issued_at, a.attempt_id)):
        item = ctx.items.get(attempt.item_id)
        resumable = item is not None and item.revision == attempt.item_revision
        if resumable and item.status != "active":
            resumable = item.status == "sealed" and attempt.mode == "sealed_mock"
        if not resumable or ctx.state.is_flagged(attempt.item_id, attempt.item_revision):
            messages.append(
                f"Open attempt {attempt.attempt_id} on {attempt.item_id} cannot be resumed: "
                "the item was revised or withdrawn"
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
                est_minutes=attempt_minutes(item),
                hide_method_title=attempt.mode in ("review", "mixed", "mock", "sealed_mock"),
                variant=attempt.variant,
                reason=f"Resume the attempt you started on {started} before anything new",
            )
        )
    return entries


def due_entries(
    ctx: CourseContext,
    schedules: list[FamilySchedule],
    held: set[str],
    messages: list[str],
    needs: list[NeedsProblem],
    exclude: set[str],
) -> list[PlanEntry]:
    today = ctx.cal.today
    due = [s for s in schedules if s.due_on is not None and s.due_on <= today]
    due.sort(
        key=lambda s: (
            RULE_PRIORITY[s.rule],
            s.due_on,
            -max((ctx.weight(c) for c in s.concept_ids), default=0.0),
            s.family_id,
        )
    )
    entries = []
    for schedule in due:
        if held & set(schedule.concept_ids):
            messages.append(
                f"Review of {schedule.family_id} waits for the prerequisite check planned today"
            )
            continue
        choice = choose_review_item(ctx, schedule.family_id, schedule.variant, exclude)
        if choice is None:
            continue
        item, fresh = choice
        exclude.add(item.id)
        note = "fresh sibling problem"
        if not fresh:
            note = "repeat of a seen problem (no independent credit)"
            needs.append(
                NeedsProblem(
                    concept_id=schedule.concept_ids[0] if schedule.concept_ids else "",
                    family_id=schedule.family_id,
                    reason="No fresh problem left in this family: needs another problem",
                )
            )
        variant = schedule.variant if item.form == "mcq" else "standard"
        overdue = (today - schedule.due_on).days
        late = f"; {overdue} day(s) overdue" if overdue > 0 else ""
        entries.append(
            PlanEntry(
                course_id=ctx.course_id,
                kind="review",
                mode="review",
                item_ids=[item.id],
                concept_ids=list(item.concept_ids),
                family_id=schedule.family_id,
                est_minutes=attempt_minutes(item),
                hide_method_title=True,
                variant=variant,
                due_on=schedule.due_on,
                overdue_days=overdue,
                reason=f"{schedule.reason}{late} - {note}",
            )
        )
    return entries


def fill(
    queues: dict[str, list[PlanEntry]],
    available: int,
    shares: dict[str, float],
    taken: set[str],
) -> tuple[list[PlanEntry], list[DisplacedEntry]]:
    """Alternate queues by share deficit (so neither due nor new work starves); entries that
    do not fit the remaining minutes are displaced explicitly."""
    pending = {name: deque(queues.get(name, [])) for name in QUEUE_ORDER}
    spent = dict.fromkeys(QUEUE_ORDER, 0)
    selected: list[PlanEntry] = []
    displaced: list[DisplacedEntry] = []
    while any(pending.values()):
        active = [name for name in QUEUE_ORDER if pending[name]]
        share_sum = sum(shares.get(n, 0.0) for n in active)
        total = sum(spent.values()) + 1

        def deficit(name: str) -> float:
            share = shares.get(name, 0.0) / share_sum if share_sum else 1 / len(active)
            return share * total - spent[name]

        name = max(active, key=lambda n: (deficit(n), -QUEUE_ORDER.index(n)))
        entry = pending[name].popleft()
        if set(entry.item_ids) & taken:
            if name in REPORT_DISPLACED:
                displaced.append(
                    DisplacedEntry(entry=entry, reason="Its problem is already planned today")
                )
            continue
        if entry.est_minutes <= available - sum(spent.values()):
            selected.append(entry)
            spent[name] += entry.est_minutes
            taken.update(entry.item_ids)
        elif name in REPORT_DISPLACED:
            displaced.append(
                DisplacedEntry(entry=entry, reason="Does not fit today's remaining minutes")
            )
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
