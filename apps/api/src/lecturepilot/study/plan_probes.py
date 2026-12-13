"""Prerequisite probes (spec §4): two failures on a concept -> one prerequisite check at a time.

A probe is bound to the failed concept's current failure streak (failures since its last
pass) and to that concept's prerequisites: a probe attempt on one of them committed after the
streak began covers the streak until a pass resets it, so later failures in the same streak
do not trigger it again. Only one probe is offered per day; it holds the reviews of the
concepts it serves. Other concepts waiting for a probe are held with an honest message. A
missing probe problem is reported and holds nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from lecturepilot.study.items import Item
from lecturepilot.study.plan_context import SECURE_STATES, CourseContext, attempt_minutes
from lecturepilot.study.plan_models import NeedsProblem, PlanEntry

PROBE_AFTER_FAILURES = 2


@dataclass
class ProbePlan:
    entries: list[PlanEntry] = field(default_factory=list)
    holds: dict[str, str] = field(default_factory=dict)  # concept id -> why its review waits
    served: dict[str, list[str]] = field(default_factory=dict)  # probe concept -> held ones
    messages: list[str] = field(default_factory=list)


def _covered(ctx: CourseContext, concept_id: str) -> bool:
    track = ctx.state.concepts[concept_id]
    start = ctx.streak_start(track)
    prerequisites = set(ctx.concepts[concept_id].prerequisites)
    return start is not None and any(
        a.mode == "probe" and a.committed_at >= start and prerequisites & set(a.concept_ids)
        for a in ctx.evidence_attempts
    )


def _probe_item(ctx: CourseContext, concept_id: str, taken: set[str]) -> Item | None:
    items = [
        i for i in ctx.concept_items(concept_id) if i.id not in taken and i.id not in ctx.open_items
    ]
    items.sort(key=lambda i: (not ctx.fresh(i.id), i.est_minutes, i.id))
    return items[0] if items else None


def probe_plan(ctx: CourseContext, exclude: set[str], needs: list[NeedsProblem]) -> ProbePlan:
    out = ProbePlan()
    candidates: list[tuple[str, str, Item]] = []
    open_probes = [a for a in ctx.state.open_attempts() if a.mode == "probe"]
    for concept_id in sorted(ctx.concepts, key=lambda c: (-ctx.weight(c), c)):
        track = ctx.state.concepts.get(concept_id)
        prerequisites = ctx.concepts[concept_id].prerequisites
        if track is None or track.failures_since_pass < PROBE_AFTER_FAILURES or not prerequisites:
            continue
        weak = [p for p in prerequisites if ctx.concept_state(p) not in SECURE_STATES]
        if not weak or _covered(ctx, concept_id):
            continue
        title = ctx.concepts[concept_id].title
        if any(set(prerequisites) & set(a.concept_ids) for a in open_probes):
            out.holds[concept_id] = (
                f"Review of '{title}' waits for the open prerequisite check: finish it first"
            )
            continue
        weak.sort(key=lambda p: (ctx.evidence(p), -ctx.weight(p), p))
        found = next(
            ((p, item) for p in weak if (item := _probe_item(ctx, p, exclude)) is not None), None
        )
        if found is None:
            for p in weak:
                needs.append(
                    NeedsProblem(
                        concept_id=p,
                        family_id=None,
                        reason=f"No problem to check prerequisite '{ctx.concepts[p].title}' "
                        f"after failures on '{title}': needs another problem",
                    )
                )
            out.messages.append(
                f"No problem is available to check the prerequisites of '{title}'; "
                "its review goes ahead"
            )
            continue
        candidates.append((concept_id, *found))
    if not candidates:
        return out
    _, chosen_p, chosen_item = candidates[0]
    chosen_title = ctx.concepts[chosen_p].title
    for concept_id, prerequisite, _ in candidates:
        title = ctx.concepts[concept_id].title
        if prerequisite == chosen_p:
            out.served.setdefault(chosen_p, []).append(concept_id)
            out.holds[concept_id] = (
                f"Review of '{title}' waits for the prerequisite check on '{chosen_title}' "
                "planned today"
            )
        else:
            out.holds[concept_id] = (
                f"Review of '{title}' waits for a prerequisite check on "
                f"'{ctx.concepts[prerequisite].title}' (one check at a time)"
            )
    failed = [ctx.concepts[c].title for c in out.served[chosen_p]]
    out.entries.append(
        PlanEntry(
            course_id=ctx.course_id,
            kind="probe",
            mode="probe",
            item_ids=[chosen_item.id],
            concept_ids=[chosen_p],
            family_id=chosen_item.family_id,
            est_minutes=attempt_minutes(chosen_item),
            reason=f"Repeated failures on {', '.join(repr(t) for t in failed)}: check "
            f"prerequisite '{chosen_title}' before more teaching",
        )
    )
    return out
