"""New work: worked-example-first acquisition blocks (placement: `plan_placement`; probes:
`plan_probes`).

Priority = exam_weight x (1 - evidence) x prerequisites_ready (spec §4), with the weight a
prerequisite inherits from not-yet-secure dependents (see `CourseContext`). Priority decides
what is learned; the core (`plan_core`) is taught in the course's own teaching order
(`course_order`: foundations first, then the lecture sequence), and a new topic starts with its
easiest fitting problem, so the start is not harder than it has to be.
"""

from __future__ import annotations

import re

from lecturepilot.study.items import Item
from lecturepilot.study.plan_context import LESSON_MINUTES, TAUGHT_MODES, CourseContext
from lecturepilot.study.plan_core import core_concepts
from lecturepilot.study.plan_models import NeedsProblem, PlanEntry, note
from lecturepilot.study.plan_reserve import choose_example


def new_work_priority(ctx: CourseContext, concept_id: str) -> float:
    ready = 1.0 if ctx.prerequisites_ready(concept_id) else 0.0
    return ctx.weight(concept_id) * (1 - ctx.evidence(concept_id)) * ready


DIFFICULTY_RANK = {"easy": 0, "medium": 1, None: 1, "hard": 2}
# A task that builds on an earlier, unshown subquestion ("Leiten Sie daraus ... her").
BACK_REFERENCE = re.compile(
    r"\b(daraus|hieraus|obige[nmrs]?|vorherige[nmrs]?|vorangehende[nmrs]?|"
    r"from (this|the previous|above)|previous (part|question))\b",
    re.IGNORECASE,
)


def within_reach(ctx: CourseContext, concept_id: str, item: Item) -> tuple[bool, bool]:
    """Sort key, False first: (the item needs a topic outside this one and its foundations
    that the learner does not know yet, the item builds on an unshown earlier subquestion)."""
    base = {concept_id} | ctx.ancestors(concept_id)
    foreign = any(c not in base and not ctx.known(c) for c in item.concept_ids)
    return foreign, bool(BACK_REFERENCE.search(item.stem))


def unseen_concepts(ctx: CourseContext) -> list[str]:
    """Concepts not yet taught or tested out, in priority order. Taught: an attempt (any
    revision) planned as teaching or later work. Tested out: a fresh, unaided, verified
    full-credit answer; an assisted or repeated pass still gets the lesson."""
    attempted = {
        cid
        for record in ctx.evidence_attempts
        if record.plan_mode in TAUGHT_MODES or record.tested_out
        for cid in record.concept_ids
    }
    pending = [c for c in ctx.concepts if c not in attempted and ctx.active(c)]
    core = core_concepts(ctx)  # pass first: the core before everything else, in course order
    return sorted(
        pending,
        key=lambda c: (
            (c not in core, ctx.rank(c) if c in core else 0)
            + (-new_work_priority(ctx, c), -ctx.weight(c), c)
        ),
    )


def learn_entries(
    ctx: CourseContext, needs: list[NeedsProblem], exclude: set[str], probed: set[str] = frozenset()
) -> tuple[list[PlanEntry], list[str]]:
    """One blocked acquisition entry per ready unseen concept (concepts with a placement probe
    planned wait for its result); returns (entries, blocked ids)."""
    entries: list[PlanEntry] = []
    blocked: list[str] = []
    for concept_id in unseen_concepts(ctx):
        if concept_id in probed:
            continue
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
                reason=note("no_problem"),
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
    # Within reach first: a self-contained problem that uses only this topic, its foundations
    # and what the learner already knows. Then keep past-exam items for mixed practice and mocks
    # when another item exists; authentic first, then the easiest and shortest.
    candidates.sort(
        key=lambda i: (
            *within_reach(ctx, concept_id, i),
            i.origin == "past_exam",
            not i.authentic,
            DIFFICULTY_RANK[i.difficulty_hint],
            i.est_minutes,
            i.id,
        )
    )
    target = candidates[0]
    example = choose_example(ctx, concept_id, target, exclude)
    if len(ctx.family_items(target.family_id)) < 2:
        needs.append(
            NeedsProblem(
                concept_id=concept_id,
                family_id=target.family_id,
                reason=note("single_problem_family"),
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
        est_minutes=ctx.example_minutes(example) + ctx.attempt_minutes(target),
        reason=f"New topic '{concept.title}' (exam weight {weight:g}, prerequisites ready): "
        f"{shown}",
    )
