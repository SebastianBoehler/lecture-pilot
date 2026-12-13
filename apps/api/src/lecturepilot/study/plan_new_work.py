"""New work: worked-example-first acquisition blocks, prerequisite probes and placement.

Priority = exam_weight x (1 - evidence) x prerequisites_ready (spec §4), with the weight a
prerequisite inherits from not-yet-secure dependents (see `CourseContext`).
"""

from __future__ import annotations

from lecturepilot.study.items import Item
from lecturepilot.study.plan_context import (
    LESSON_MINUTES,
    SECURE_STATES,
    CourseContext,
    attempt_minutes,
    example_minutes,
)
from lecturepilot.study.plan_models import NeedsProblem, PlanEntry

PROBE_AFTER_FAILURES = 2


def new_work_priority(ctx: CourseContext, concept_id: str) -> float:
    ready = 1.0 if ctx.prerequisites_ready(concept_id) else 0.0
    return ctx.weight(concept_id) * (1 - ctx.evidence(concept_id)) * ready


def unseen_concepts(ctx: CourseContext) -> list[str]:
    """Concepts with no committed attempt on any of their items, in priority order."""
    attempted = {cid for records in ctx.attempts_by_item.values() for cid in records[0].concept_ids}
    pending = [c for c in ctx.concepts if c not in attempted]
    return sorted(pending, key=lambda c: (-new_work_priority(ctx, c), -ctx.weight(c), c))


def learn_entries(
    ctx: CourseContext, needs: list[NeedsProblem], exclude: set[str]
) -> tuple[list[PlanEntry], list[str]]:
    """One blocked acquisition entry per ready unseen concept; returns (entries, blocked ids)."""
    entries: list[PlanEntry] = []
    blocked: list[str] = []
    for concept_id in unseen_concepts(ctx):
        if not ctx.prerequisites_ready(concept_id):
            blocked.append(concept_id)
            continue
        entry = _learn_entry(ctx, concept_id, needs, exclude)
        if entry is not None:
            entries.append(entry)
    return entries, blocked


def _learn_entry(
    ctx: CourseContext, concept_id: str, needs: list[NeedsProblem], exclude: set[str]
) -> PlanEntry:
    concept = ctx.concepts[concept_id]
    weight = ctx.weight(concept_id)
    candidates = [
        i
        for i in ctx.concept_items(concept_id)
        if ctx.fresh(i.id) and i.id not in ctx.open_items and i.id not in exclude
    ]
    if not candidates:
        needs.append(
            NeedsProblem(
                concept_id=concept_id,
                family_id=None,
                reason="No practice problem for this concept yet: needs another problem",
            )
        )
        return PlanEntry(
            course_id=ctx.course_id,
            kind="lesson",
            mode=None,
            concept_ids=[concept_id],
            est_minutes=LESSON_MINUTES,
            reason=f"New topic '{concept.title}' (weight {weight:g}): lesson page only, "
            "no practice problem available yet",
        )
    # Keep past-exam items for mixed practice and mocks when another item exists.
    candidates.sort(key=lambda i: (i.origin == "past_exam", not i.authentic, i.est_minutes, i.id))
    target = candidates[0]
    example = _worked_example(ctx, concept_id, target)
    if len(ctx.family_items(target.family_id)) < 2:
        needs.append(
            NeedsProblem(
                concept_id=concept_id,
                family_id=target.family_id,
                reason="Only one problem in this family: a delayed check needs another problem",
            )
        )
    shown = f"worked example ({example.id}) first, then attempt" if example else "lesson page first"
    return PlanEntry(
        course_id=ctx.course_id,
        kind="learn",
        mode="new",
        item_ids=[target.id],
        concept_ids=[concept_id],
        family_id=target.family_id,
        worked_example_item_id=example.id if example else None,
        est_minutes=example_minutes(example) + attempt_minutes(target),
        reason=f"New topic '{concept.title}' (exam weight {weight:g}, prerequisites ready): "
        f"{shown}",
    )


def _worked_example(ctx: CourseContext, concept_id: str, target: Item) -> Item | None:
    """A different item of the concept with a solution. Showing a solution spends that item's
    freshness, so a sibling is preferred only when the family keeps another fresh problem for
    the delayed check; then another family of the concept; then the last sibling."""
    options = [
        i
        for i in ctx.concept_items(concept_id)
        if i.id != target.id and (i.private.worked_solution or i.private.reference)
    ]

    def rank(i: Item) -> int:
        if i.family_id != target.family_id:
            return 1
        return 0 if len(ctx.family_items(i.family_id)) >= 3 else 2

    options.sort(key=lambda i: (rank(i), not i.authentic, i.id))
    return options[0] if options else None


def probe_entries(ctx: CourseContext, exclude: set[str]) -> tuple[list[PlanEntry], set[str]]:
    """After two verified failures on a concept, probe one weak prerequisite at a time.
    Returns (probe entries, concepts whose further teaching/review waits for the probe)."""
    entries: list[PlanEntry] = []
    held: set[str] = set()
    probed_items: set[str] = set(exclude)
    open_probe = any(a.mode == "probe" for a in ctx.state.open_attempts())
    for concept_id in sorted(ctx.concepts):
        track = ctx.state.concepts.get(concept_id)
        prerequisites = ctx.concepts[concept_id].prerequisites
        if track is None or track.failures_since_pass < PROBE_AFTER_FAILURES or not prerequisites:
            continue
        probed_since = [
            a
            for a in ctx.mode_committed("probe")
            if track.last_failure_at and a.committed_at > track.last_failure_at
        ]
        weak = [p for p in prerequisites if ctx.concept_state(p) not in SECURE_STATES]
        if probed_since or not weak:
            continue
        held.add(concept_id)
        if open_probe:
            continue  # one probe at a time: finish the open one first
        weak.sort(key=lambda p: (ctx.evidence(p), -ctx.weight(p), p))
        item = _probe_item(ctx, weak[0], probed_items)
        if item is None:
            continue
        probed_items.add(item.id)
        entries.append(
            PlanEntry(
                course_id=ctx.course_id,
                kind="probe",
                mode="probe",
                item_ids=[item.id],
                concept_ids=[weak[0]],
                family_id=item.family_id,
                est_minutes=attempt_minutes(item),
                reason=f"{track.failures_since_pass} failures on "
                f"'{ctx.concepts[concept_id].title}': check prerequisite "
                f"'{ctx.concepts[weak[0]].title}' before more teaching",
            )
        )
    return entries, held


def _probe_item(ctx: CourseContext, concept_id: str, taken: set[str]) -> Item | None:
    items = [i for i in ctx.concept_items(concept_id) if i.id not in taken]
    items = [i for i in items if i.id not in ctx.open_items]
    items.sort(key=lambda i: (not ctx.fresh(i.id), i.est_minutes, i.id))
    return items[0] if items else None


def placement_entries(ctx: CourseContext) -> list[PlanEntry]:
    """Optional diagnostic: one unaided item per high-weight concept, confidence after."""
    weights = sorted({ctx.weight(c) for c in ctx.concepts}, reverse=True)
    if not weights:
        return []
    threshold = weights[len(weights) // 2] if len(weights) > 1 else weights[0]
    entries = []
    for concept_id in sorted(ctx.concepts, key=lambda c: (-ctx.weight(c), c)):
        if ctx.weight(concept_id) < threshold:
            continue
        items = [i for i in ctx.concept_items(concept_id) if ctx.fresh(i.id)]
        items.sort(key=lambda i: (i.origin == "past_exam", i.est_minutes, not i.authentic, i.id))
        if not items or any(items[0].id in e.item_ids for e in entries):
            continue
        entries.append(
            PlanEntry(
                course_id=ctx.course_id,
                kind="placement",
                mode="placement",
                item_ids=[items[0].id],
                concept_ids=[concept_id],
                family_id=items[0].family_id,
                est_minutes=attempt_minutes(items[0]),
                reason=f"Optional placement check on '{ctx.concepts[concept_id].title}' "
                f"(weight {ctx.weight(concept_id):g}): one unaided try, then rate confidence; "
                "seeds evidence and primes later learning",
            )
        )
    return entries
