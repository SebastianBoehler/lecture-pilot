"""Concept and item-bank views for the knowledge routes.

`exam_weight` is the concept's share of the course's exam weight (0..1); the raw weight is
kept next to it. Self-marked successes that no grade verified are counted apart
(`self_graded_passes`): they schedule reviews but earn no mastery credit. `next_due_at` is
the earliest due date the planner's family schedules give the concept.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date

from lecturepilot.study.credit import UNKNOWN
from lecturepilot.study.items import FACETS, Item
from lecturepilot.study.knowledge import Concept, KnowledgeSnapshot
from lecturepilot.study.learner_state import AttemptRecord, LearnerState
from lecturepilot.study.plan_models import CoursePlan
from lecturepilot.study_api.item_wire import bank_item_view
from lecturepilot.study_api.knowledge_models import (
    BankItem,
    ConceptCounts,
    ConceptsView,
    ConceptView,
    EdgeView,
    FacetEvidence,
    OwnerFlags,
)
from lecturepilot.study.ingest.records import MaterialsFile

BANK_STATUSES = frozenset({"active", "flagged", "quarantined"})


def self_marked_full(record: AttemptRecord, item: Item | None) -> bool:
    """The learner ticked every criterion of the rubric revision they answered."""
    return (
        item is not None
        and record.self_marked is not None
        and set(record.self_marked) == item.private.criterion_ids()
    )


def self_graded_pass(record: AttemptRecord, item: Item | None) -> bool:
    """A full self-mark that no grade has verified (yet)."""
    return self_marked_full(record, item) and not record.verified


def answered_item(snapshot: KnowledgeSnapshot, record: AttemptRecord) -> Item | None:
    """The exact revision the attempt answered (never another revision's rubric)."""
    return snapshot.item_revision(record.item_id, record.item_revision)


def next_due(course_plan: CoursePlan | None) -> dict[str, date]:
    due: dict[str, date] = {}
    for schedule in course_plan.schedule if course_plan else []:
        if schedule.due_on is None:
            continue
        for concept_id in schedule.concept_ids:
            if concept_id not in due or schedule.due_on < due[concept_id]:
                due[concept_id] = schedule.due_on
    return due


def facet_profile(state: LearnerState, concept_id: str) -> list[FacetEvidence]:
    tracks = state.facets.get(concept_id, {})
    return [
        FacetEvidence(
            facet=facet,
            state=track.state,
            delayed_passes=track.delayed_passes,
            observations=len(track.history),
        )
        for facet in (*FACETS, UNKNOWN)
        if (track := tracks.get(facet)) is not None
    ]


def concept_view(
    concept: Concept,
    snapshot: KnowledgeSnapshot,
    state: LearnerState,
    due: dict[str, date],
    has_lesson: bool,
    total: float,
    records: list[AttemptRecord],
    item_count: int,
) -> ConceptView:
    track = state.concepts.get(concept.id)
    last = max((a.committed_at for a in records if a.committed_at), default=None)
    return ConceptView(
        id=concept.id,
        title=concept.title,
        summary=concept.summary,
        kind=concept.kind,
        exam_weight=concept.exam_weight / total if total else 0.0,
        raw_exam_weight=concept.exam_weight,
        weight_basis=concept.weight_basis,
        evidence_state=track.state if track else "untested",
        delayed_passes=track.delayed_passes if track else 0,
        facets=facet_profile(state, concept.id),
        counts=ConceptCounts(
            attempts=len(records),
            unaided_passes=sum(1 for a in records if a.full_credit and not a.assisted),
            failures=sum(1 for a in records if a.outcome == "failed"),
            self_graded_passes=sum(
                1 for a in records if self_graded_pass(a, answered_item(snapshot, a))
            ),
        ),
        last_attempt_at=last.isoformat() if last else None,
        next_due_at=due.get(concept.id),
        item_count=item_count,
        has_lesson=has_lesson,
        owner_flags=OwnerFlags(
            not_examined="not_examined" in concept.owner_flags,
            relevance=state.relevance.get(concept.id, "normal"),
        ),
        prerequisites=list(concept.prerequisites),
        confusable_with=list(concept.confusable_with),
    )


def concepts_view(
    snapshot: KnowledgeSnapshot,
    state: LearnerState,
    course_plan: CoursePlan | None,
    lessons: set[str],
) -> ConceptsView:
    due = next_due(course_plan)
    total = sum(c.exam_weight for c in snapshot.concepts)
    records = defaultdict(list)
    for a in state.committed():
        for cid in a.concept_ids:
            records[cid].append(a)
    counts = Counter(cid for i in snapshot.items if i.status == "active" for cid in i.concept_ids)
    concepts = [
        concept_view(c, snapshot, state, due, c.id in lessons, total, records[c.id], counts[c.id])
        for c in sorted(snapshot.concepts, key=lambda c: (-c.exam_weight, c.title))
    ]
    edges: list[EdgeView] = []
    seen: set[frozenset[str]] = set()
    for c in snapshot.concepts:
        edges += [EdgeView(from_=p, to=c.id, kind="prerequisite") for p in c.prerequisites]
        for other in c.confusable_with:
            if (pair := frozenset({c.id, other})) not in seen:
                seen.add(pair)
                edges.append(EdgeView(from_=c.id, to=other, kind="confusable"))
    return ConceptsView(concepts=concepts, edges=edges)


def bank(
    snapshot: KnowledgeSnapshot,
    state: LearnerState,
    materials: MaterialsFile,
    concept_id: str | None,
) -> list[BankItem]:
    seen = {a.item_id for a in state.attempts} | set(state.exposed_items)
    fresh = Counter(
        i.family_id for i in snapshot.items if i.status == "active" and i.id not in seen
    )
    rows = []
    for item in sorted(snapshot.items, key=lambda i: (i.family_id, i.id)):
        if item.status not in BANK_STATUSES:
            continue  # sealed items stay out of the bank until their mock
        if concept_id is not None and concept_id not in item.concept_ids:
            continue
        track_states = [state.concepts.get(c) for c in item.concept_ids]
        states = [t.state for t in track_states if t is not None]
        status = "flagged" if state.is_flagged(item.id, item.revision) else item.status
        rows.append(
            BankItem(
                item=bank_item_view(item, materials),
                status=status,
                origin=item.origin,
                form=item.form,
                est_minutes=item.est_minutes,
                evidence_state=states[0] if states else "untested",
                # Practising the family's last unseen item spends its delayed check.
                reserved=item.id not in seen and fresh[item.family_id] == 1,
            )
        )
    return rows
