"""One item reservation policy shared by every queue.

- Items already planned today (`taken`) and items with an open attempt are never reused.
- A family's last fresh item is reserved for that family's delayed check: only a learn target
  or a review may spend it. Mixed work and exams take it only
  from a family nobody has attempted while each of its concepts keeps another fresh item
  (`spare_for_practice`).
- Worked examples prefer items whose solution was already exposed (showing it again costs no
  freshness); otherwise a fresh item whose family keeps another fresh one, or one leaving
  enough checks across families. Otherwise the lesson comes first.
- A review must cover the concepts it was scheduled for. Among equally authentic items it
  prefers one that checks the learner's weak facets and failed criteria. It prefers a fresh
  sibling, then a
  fresh item of another family of the same concepts (one that keeps a spare, else the last
  fresh item of a family nobody has attempted yet: it has no delayed check to reserve for),
  then a repeat; a same-day rehearsal (exam eve) accepts only a fresh item.
"""

from __future__ import annotations

from lecturepilot.study.credit import applied_concepts
from lecturepilot.study.items import Item
from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_models import FamilySchedule


def available(ctx: CourseContext, item: Item, taken: set[str]) -> bool:
    return ctx.usable(item) and item.id not in taken and item.id not in ctx.open_items


def fresh_left(ctx: CourseContext, family_id: str, taken: set[str]) -> list[Item]:
    return [i for i in ctx.family_items(family_id) if available(ctx, i, taken) and ctx.fresh(i.id)]


def spare_fresh(ctx: CourseContext, item: Item, taken: set[str]) -> bool:
    """Spending this fresh item still leaves another fresh item in its family."""
    return any(i.id != item.id for i in fresh_left(ctx, item.family_id, taken))


def spare_for_practice(ctx: CourseContext, item: Item, taken: set[str]) -> bool:
    """Mixed work or an exam may spend this fresh item: its family keeps a spare or nobody has
    attempted it, and each of its concepts keeps fresh items for its own checks (two before
    the learner has worked on it, one after; heuristic)."""
    if not spare_fresh(ctx, item, taken) and item.family_id in ctx.attempted_families:
        return False
    return all(
        sum(
            i.id != item.id and available(ctx, i, taken) and ctx.fresh(i.id)
            for i in ctx.concept_items(c)
        )
        >= (1 if c in ctx.worked_topics else 2)
        for c in item.concept_ids
    )


def spare_for_teaching(item: Item, others: list[Item], *, before_attempt: bool = False) -> bool:
    """A distinct exercise can teach a topic even if it has no textual near-duplicate.

    Keep two unseen checks, including an applied one, per topic. In a lesson without an
    issued target also reserve the first attempt. The caller excludes busy and seen items.
    """
    for c in item.concept_ids:
        pool = [i for i in others if i.id != item.id and c in i.concept_ids]
        if len(pool) < 2 + int(before_attempt) or not any(c in applied_concepts(i) for i in pool):
            return False
    return True


def choose_example(
    ctx: CourseContext, concept_id: str, target: Item, taken: set[str]
) -> Item | None:
    options = [
        i
        for i in ctx.concept_items(concept_id)
        if i.id != target.id
        and available(ctx, i, taken)
        and (i.private.worked_solution or i.private.reference)
    ]
    exposed = [i for i in options if not ctx.fresh(i.id)]
    if exposed:
        exposed.sort(key=lambda i: (not i.authentic, i.family_id != target.family_id, i.id))
        return exposed[0]
    spent = taken | {target.id}
    fresh = [
        i
        for i in options
        if spare_fresh(ctx, i, spent)
        or spare_for_teaching(
            i, [j for j in ctx.concept_items(concept_id) if j.id not in spent and ctx.fresh(j.id)]
        )
    ]
    fresh.sort(key=lambda i: (i.family_id != target.family_id, not i.authentic, i.id))
    return fresh[0] if fresh else None


def _fresh_rank(ctx: CourseContext, schedule: FamilySchedule):
    """Authentic first (never traded away), then the item that checks what went wrong: the
    learner's weak facets on these concepts, then the criteria they failed in this family."""

    def rank(i: Item) -> tuple:
        no_choices = schedule.variant == "without_choices" and i.form == "mcq"
        facets, criteria = ctx.weakness(i, schedule.concept_ids)
        return (no_choices, not i.authentic, -facets, -criteria, not i.applied, i.est_minutes, i.id)

    return rank


def choose_review(
    ctx: CourseContext, schedule: FamilySchedule, taken: set[str], *, require_fresh: bool
) -> tuple[Item, bool] | None:
    want = set(schedule.concept_ids)
    same = [i for i in ctx.family_items(schedule.family_id) if available(ctx, i, taken)]
    covering = [i for i in same if want <= set(i.concept_ids)]
    others: list[Item] = []
    if want:
        first = sorted(want)[0]
        others = [
            i
            for i in ctx.concept_items(first)
            if i.family_id != schedule.family_id
            and want <= set(i.concept_ids)
            and available(ctx, i, taken)
        ]
    if not covering and not others:
        covering = same  # nothing covers every scheduled concept: stay within the family
    rank = _fresh_rank(ctx, schedule)
    fresh_same = sorted((i for i in covering if ctx.fresh(i.id)), key=rank)
    if fresh_same:
        return fresh_same[0], True
    fresh_other = [i for i in others if ctx.fresh(i.id)]
    spendable = sorted(
        (
            i
            for i in fresh_other
            if spare_fresh(ctx, i, taken) or i.family_id not in ctx.attempted_families
        ),
        key=lambda i: (not spare_fresh(ctx, i, taken), *rank(i)),
    )
    if spendable:
        return spendable[0], True
    repeats = covering or others
    if require_fresh or not repeats:
        return None
    repeats.sort(key=lambda i: (ctx.last_attempt_at(i.id) or ctx.state.as_of, i.id))
    return repeats[0], False
