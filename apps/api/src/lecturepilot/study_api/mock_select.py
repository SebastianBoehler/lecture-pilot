"""Item selection for on-demand mocks.

Blueprint: each concept gets minutes in proportion to its exam weight (past-exam points when
known). Within a concept, past-exam items come first, then exercise-sheet items, then
generated items when allowed; items seen in the last `RECENT_DAYS` days and families
already used come last. The chosen items are interleaved by concept so neighbouring
questions differ. Items with an open attempt, flagged or sealed items are never chosen.

A mock may spend a family's last fresh item (the planner keeps it for a delayed check): a
mock is itself an unaided, delayed retrieval test. It prefers any other item of the concept
first and says in `selection_note` how many reserved items it used.

A sealed mock is the sealed paper's own items in page order.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta

from lecturepilot.study.items import Item
from lecturepilot.study.knowledge import KnowledgeSnapshot
from lecturepilot.study.learner_state import LearnerState

RECENT_DAYS = 7
DEFAULT_MINUTES = 60
ORIGIN_RANK = {"past_exam": 0, "exercise_sheet": 1, "generated": 2}


def _seen_at(state: LearnerState) -> dict[str, datetime]:
    seen: dict[str, datetime] = dict(state.exposed_items)
    for record in state.attempts:
        stamp = record.committed_at or record.issued_at
        if stamp is not None and (record.item_id not in seen or stamp > seen[record.item_id]):
            seen[record.item_id] = stamp
    return seen


def select_mock(
    snapshot: KnowledgeSnapshot,
    state: LearnerState,
    minutes: int,
    concept_ids: list[str] | None,
    include_generated: bool,
    at: datetime,
) -> tuple[list[Item], str]:
    open_items = {a.item_id for a in state.open_attempts()}
    wanted = set(concept_ids) if concept_ids else None
    concepts = [
        c
        for c in snapshot.concepts
        if (wanted is None or c.id in wanted) and (c.exam_weight > 0 or wanted is not None)
    ]
    usable = [
        i
        for i in snapshot.items
        if i.status == "active"
        and i.id not in open_items
        and not state.is_flagged(i.id, i.revision)
        and (include_generated or i.authentic)
    ]
    seen = _seen_at(state)
    recent = at - timedelta(days=RECENT_DAYS)
    fresh = Counter(i.family_id for i in usable if i.id not in seen)

    def reserved(item: Item) -> bool:
        return item.id not in seen and fresh[item.family_id] <= 1

    weights = {c.id: c.exam_weight for c in concepts}
    if not sum(weights.values()):  # owner-chosen topics without weight: equal shares
        weights = dict.fromkeys(weights, 1.0)
    total = sum(weights.values()) or 1.0
    budget = {cid: minutes * weight / total for cid, weight in weights.items()}
    by_concept: dict[str, list[Item]] = defaultdict(list)
    for item in usable:
        home = next((cid for cid in item.concept_ids if cid in budget), None)
        if home is not None:
            by_concept[home].append(item)

    def rank(item: Item) -> tuple:
        last = seen.get(item.id)
        recently = last is not None and last >= recent
        return (recently, reserved(item), ORIGIN_RANK[item.origin], last or at, item.id)

    chosen: dict[str, list[Item]] = defaultdict(list)
    families: set[str] = set()
    used = 0
    for concept in sorted(concepts, key=lambda c: (-budget[c.id], c.id)):
        spent = 0.0
        for item in sorted(by_concept[concept.id], key=rank):
            if spent >= budget[concept.id] or used + item.est_minutes > minutes:
                break
            if item.family_id in families:
                continue
            chosen[concept.id].append(item)
            families.add(item.family_id)
            spent += item.est_minutes
            used += item.est_minutes
    leftovers = sorted(
        (i for c in concepts for i in by_concept[c.id] if i not in chosen[c.id]),
        key=lambda i: (-budget.get(i.concept_ids[0], 0.0), rank(i)),
    )
    for item in leftovers:  # fill the remaining time, highest weight first
        if used + item.est_minutes > minutes or item.family_id in families:
            continue
        home = next(cid for cid in item.concept_ids if cid in budget)
        chosen[home].append(item)
        families.add(item.family_id)
        used += item.est_minutes
    ordered = _interleave([chosen[c.id] for c in concepts if chosen[c.id]])
    note = f"{len(ordered)} problems, about {used} min, from {len(chosen)} topics"
    recent_used = sum(1 for i in ordered if (s := seen.get(i.id)) is not None and s >= recent)
    if recent_used:
        note += f"; {recent_used} seen in the last {RECENT_DAYS} days (no fresh alternative)"
    if spent_reserve := sum(1 for i in ordered if reserved(i)):
        note += f"; {spent_reserve} last unseen problem(s) of their family, kept for later review"
    return ordered, note


def _interleave(groups: list[list[Item]]) -> list[Item]:
    queues = sorted(groups, key=len, reverse=True)
    out: list[Item] = []
    while any(queues):
        for queue in queues:
            if queue:
                out.append(queue.pop(0))
    return out


def sealed_papers(snapshot: KnowledgeSnapshot) -> dict[str, list[Item]]:
    """Sealed past papers (by path) with their items in page order."""
    sealed = {m.digest: m.path for m in snapshot.materials if m.sealed and m.role == "past_exam"}
    papers: dict[str, list[Item]] = defaultdict(list)
    for item in snapshot.items:
        if item.status != "sealed":
            continue
        anchor = next((a for a in item.anchors if a.material_digest in sealed), None)
        if anchor is not None:
            papers[sealed[anchor.material_digest]].append(item)
    for items in papers.values():
        items.sort(key=lambda i: (min(a.page for a in i.anchors), i.id))
    return dict(sorted(papers.items()))
