"""New work: worked-example-first acquisition blocks and placement (probes: `plan_probes`).

Priority = exam_weight x (1 - evidence) x prerequisites_ready (spec §4), with the weight a
prerequisite inherits from not-yet-secure dependents (see `CourseContext`).
"""

from __future__ import annotations

from statistics import median

from lecturepilot.study.plan_context import (
    LESSON_MINUTES,
    CourseContext,
    attempt_minutes,
    example_minutes,
)
from lecturepilot.study.plan_models import NeedsProblem, PlanEntry
from lecturepilot.study.plan_reserve import choose_example


def new_work_priority(ctx: CourseContext, concept_id: str) -> float:
    ready = 1.0 if ctx.prerequisites_ready(concept_id) else 0.0
    return ctx.weight(concept_id) * (1 - ctx.evidence(concept_id)) * ready


def unseen_concepts(ctx: CourseContext) -> list[str]:
    """Concepts without an evidence-bearing attempt (any revision), in priority order."""
    attempted = {cid for record in ctx.evidence_attempts for cid in record.concept_ids}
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
        entries.append(entry)
        exclude.update(entry.item_ids)
        if entry.worked_example_item_id:
            exclude.add(entry.worked_example_item_id)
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
    example = choose_example(ctx, concept_id, target, exclude)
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


def placement_active(ctx: CourseContext) -> bool:
    """Placement runs until skipped, until its checks are all done, or until other work is
    committed; it is never forced."""
    if ctx.state.placement_skipped:
        return False
    if any(a.mode != "placement" for a in ctx.state.committed()):
        return False
    return bool(placement_entries(ctx))


def placement_entries(ctx: CourseContext) -> list[PlanEntry]:
    """Optional diagnostic: one unaided item per concept weighted at or above the median of all
    concept weights, confidence after; concepts already attempted are done."""
    if not ctx.concepts:
        return []
    threshold = median(ctx.weight(c) for c in ctx.concepts)
    attempted = {cid for a in ctx.state.attempts for cid in a.concept_ids}
    entries = []
    for concept_id in sorted(ctx.concepts, key=lambda c: (-ctx.weight(c), c)):
        if ctx.weight(concept_id) < threshold or concept_id in attempted:
            continue
        items = [
            i
            for i in ctx.concept_items(concept_id)
            if ctx.fresh(i.id) and i.id not in ctx.open_items
        ]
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
