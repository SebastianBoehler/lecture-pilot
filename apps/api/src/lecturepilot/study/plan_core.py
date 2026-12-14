"""Pass first (heuristic): secure the topics that carry a pass before filling in the rest.

The core is the smallest set of active concepts, heaviest first by own weight (exam weight
scaled by the learner's relevance call), that reaches `PASS_SHARE` of the total weight, plus
the active prerequisites they build on. New work on the core always comes first. When the
days left cannot cover every open topic (the deadline-risk estimate) and less than
`CORE_SECURED` of the core's weight is secured (solved alone at least once), new topics
outside the core leave the day's new-work queue: the time goes to the core, its reviews and
mixed practice, and they only fill minutes left over once no core topic still waits (on a
placement check or a prerequisite); the rest wait under Keep going.
Reviews and mastery checks are never held back.
"""

from __future__ import annotations

from lecturepilot.study.plan_context import SECURE_STATES, CourseContext
from lecturepilot.study.plan_risk import deadline_risk

PASS_SHARE = 0.6  # a typical 50 % pass mark plus a safety margin
CORE_SECURED = 0.9  # a few stubborn core topics do not hold back everything else


def core_concepts(ctx: CourseContext) -> frozenset[str]:
    cached = getattr(ctx, "_core", None)
    if cached is not None:
        return cached
    own = ctx.own_weights
    active = [c for c in ctx.concepts if ctx.active(c) and own[c] > 0]
    total = sum(own[c] for c in active)
    core: set[str] = set()
    reached = 0.0
    for concept_id in sorted(active, key=lambda c: (-own[c], c)):
        if total <= 0 or reached >= PASS_SHARE * total:
            break
        core.add(concept_id)
        reached += own[concept_id]
    for concept_id in list(core):
        core |= {a for a in ctx.ancestors(concept_id) if ctx.active(a)}
    ctx._core = frozenset(core)
    return ctx._core


def core_secured(ctx: CourseContext) -> float:
    """Share (0..1) of the core's own weight that is secured."""
    core = core_concepts(ctx)
    total = sum(ctx.own_weights[c] for c in core)
    if total <= 0:
        return 1.0
    done = sum(ctx.own_weights[c] for c in core if ctx.concept_state(c) in SECURE_STATES)
    return done / total


def pass_first(ctx: CourseContext, minutes: int) -> bool:
    """Whether new topics outside the core wait: short of time before the exam, with a
    proper core that is not yet secured."""
    core = core_concepts(ctx)
    outside = any(ctx.active(c) and c not in core for c in ctx.concepts)
    if not core or not outside or core_secured(ctx) >= CORE_SECURED:
        return False
    return deadline_risk(ctx, minutes) is not None
