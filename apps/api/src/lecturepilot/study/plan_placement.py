"""Placement: a short, system-bounded diagnostic so the plan starts from what the learner
already knows. It is never a learner decision and never a wall of tasks (heuristics):

- At most `PLACEMENT_PROBES` probes and `PLACEMENT_MINUTES` estimated minutes in total,
  reserved at issue: open probes count with their estimate, answered ones with their time.
  Probes are issued only from the plan (the attempts route refuses a direct placement).
- One unaided probe per concept in the pass-first core (`plan_core`: the exam-heavy topics and
  what they build on) or weighted at or above the median; core first, each in the course's
  teaching order, so it checks the foundations the learner brings before what builds on
  them. On a short item (estimate at most `SHORT_ITEM_MINUTES`), easiest first, recall-type
  forms first, never a past paper.
- It stops early once the result is clear: `STOP_AFTER_MISSES` misses in a row (start
  teaching instead).
- Probes alternate with new topics in the new-work queue from the start; a concept with a probe
  planned gets its lesson after the result; only a fresh, unaided, verified pass tests it out.
  A worksheet item planned as a probe counts as one (its issue records the entry mode).
- It belongs to the start: other work committed on an earlier day ends it, as does a legacy
  `skip_placement` event.
"""

from __future__ import annotations

from statistics import median

from lecturepilot.study.items import Item
from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_core import core_concepts
from lecturepilot.study.plan_models import PlanEntry
from lecturepilot.study.plan_new_work import DIFFICULTY_RANK, within_reach
from lecturepilot.study.plan_reserve import spare_fresh

PLACEMENT_PROBES = 8
PLACEMENT_MINUTES = 20
SHORT_ITEM_MINUTES = 6
STOP_AFTER_MISSES = 3
FORM_ORDER = ("recall", "mcq", "numeric", "explain", "ordering", "free_response", "derivation")


def placement_entries(ctx: CourseContext, exclude: set[str]) -> list[PlanEntry]:
    if ctx.state.placement_skipped or not ctx.concepts:
        return []
    if any(
        a.plan_mode != "placement" and ctx.cal.local_date(a.committed_at) < ctx.cal.today
        for a in ctx.state.committed()
    ):
        return []
    done = sorted(ctx.mode_committed("placement"), key=lambda a: a.committed_at)
    verified = [a for a in done if a.verified]
    recent = verified[-STOP_AFTER_MISSES:]
    if len(recent) == STOP_AFTER_MISSES and not any(a.full_credit for a in recent):
        return []
    issued = [a for a in ctx.state.open_attempts() if a.plan_mode == "placement"]
    left = PLACEMENT_PROBES - len(done) - len(issued)
    minutes = PLACEMENT_MINUTES - sum(ctx.committed_minutes(a) for a in done)
    minutes -= sum(
        ctx.attempt_minutes(ctx.items[a.item_id]) for a in issued if a.item_id in ctx.items
    )
    attempted = {c for a in ctx.state.attempts for c in a.concept_ids}
    missed = placement_misses(ctx)
    core = core_concepts(ctx)
    threshold = median(ctx.weight(c) for c in ctx.concepts)
    candidates = core | {c for c in ctx.concepts if ctx.weight(c) >= threshold}
    entries: list[PlanEntry] = []
    for concept_id in sorted(candidates, key=lambda c: (c not in core, ctx.rank(c))):
        if left <= 0 or minutes <= 0:
            break
        if concept_id in attempted:
            continue
        if not ctx.active(concept_id):
            continue
        if ctx.ancestors(concept_id) & missed:
            continue  # a missed foundation is taught before anything built on it is tested
        probe = _probe_item(ctx, concept_id, exclude)
        if probe is None or ctx.attempt_minutes(probe) > minutes:
            continue
        exclude.add(probe.id)
        left -= 1
        minutes -= ctx.attempt_minutes(probe)
        entries.append(
            PlanEntry(
                course_id=ctx.course_id,
                kind="placement",
                mode="placement",
                item_ids=[probe.id],
                concept_ids=[concept_id],
                family_id=probe.family_id,
                est_minutes=ctx.attempt_minutes(probe),
                reason=f"Placement probe on '{ctx.concepts[concept_id].title}' (weight "
                f"{ctx.weight(concept_id):g}): one short unaided try so the plan starts from "
                "what you know; a pass tests the topic out (bounded diagnostic, heuristic)",
            )
        )
    return entries


def placement_misses(ctx: CourseContext) -> set[str]:
    """Topics whose placement check was not passed and that are not yet worked through."""
    return {
        c
        for a in ctx.mode_committed("placement")
        if not a.full_credit
        for c in a.concept_ids
        if not ctx.known(c)
    }


def _probe_item(ctx: CourseContext, concept_id: str, exclude: set[str]) -> Item | None:
    items = [
        i
        for i in ctx.concept_items(concept_id)
        if ctx.fresh(i.id)
        and i.id not in exclude
        and i.origin != "past_exam"
        and i.est_minutes <= SHORT_ITEM_MINUTES
    ]
    # keep a fresh sibling for the delayed checks where possible
    items.sort(
        key=lambda i: (
            *within_reach(ctx, concept_id, i),
            not spare_fresh(ctx, i, exclude),
            DIFFICULTY_RANK[i.difficulty_hint],
            _rank(i.form),
            i.est_minutes,
            not i.authentic,
            i.id,
        )
    )
    return items[0] if items else None


def _rank(form: str) -> int:
    return FORM_ORDER.index(form) if form in FORM_ORDER else len(FORM_ORDER)


def alternate(
    probes: list[PlanEntry], learn: list[PlanEntry], missed: set[str] = frozenset()
) -> list[PlanEntry]:
    """Probes interleaved with new topics: probe, topic, probe, topic, ... A topic whose
    placement check was just missed is taught first, before the next check."""
    first = [e for e in learn if set(e.concept_ids) & missed][:1]
    learn = [e for e in learn if e not in first]
    out: list[PlanEntry] = list(first)
    for n in range(max(len(probes), len(learn))):
        out += probes[n : n + 1] + learn[n : n + 1]
    return out
