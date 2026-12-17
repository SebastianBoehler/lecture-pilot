"""Build one KnowledgeSnapshot from the harvested artifacts and the owner's overrides."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field

from lecturepilot.study.ingest.assemble_concepts import ResolvedConcept
from lecturepilot.study.ingest.assemble_items import authentic_item, generated_item, with_revision
from lecturepilot.study.ingest.gaps import gap_item_id
from lecturepilot.study.ingest.join import Draft
from lecturepilot.study.ingest.records import Overrides
from lecturepilot.study.ingest.weights import WeightItem, exam_weights
from lecturepilot.study.knowledge import Concept, Item, KnowledgeSnapshot, Material


@dataclass
class Harvest:
    materials: list[Material]
    drafts: list[Draft] = field(default_factory=list)
    criteria: dict[str, dict] = field(default_factory=dict)
    tags: dict[str, list[str]] = field(default_factory=dict)
    gaps: dict[str, dict] = field(default_factory=dict)  # concept id -> gap result + anchors
    report: dict = field(default_factory=dict)


def authentic_items(
    harvest: Harvest, overrides: Overrides, sealed_paths: set[str], remap: Callable[[str], str]
) -> list[Item]:
    items = []
    for draft in harvest.drafts:
        status = (
            "sealed"
            if draft.path in sealed_paths
            else "flagged"
            if draft.id in overrides.item_flags
            else "active"
        )
        concept_ids = list(dict.fromkeys(remap(c) for c in harvest.tags.get(draft.id, [])))
        criteria = harvest.criteria.get(draft.id)
        if criteria and len(concept_ids) > 1:
            criteria = {
                "criteria": [
                    {**c, "concept_id": remap(c["concept_id"])} if c.get("concept_id") else c
                    for c in criteria["criteria"]
                ]
            }
        built = authentic_item(draft, criteria, concept_ids, status)
        if isinstance(built, str):
            harvest.report["excluded_items"].append({"item_id": draft.id, "reason": built})
        else:
            items.append(built)
    return items


def build_snapshot(
    course_id: str,
    harvest: Harvest,
    concepts: list[ResolvedConcept],
    authentic: list[Item],
    overrides: Overrides,
    previous: KnowledgeSnapshot | None,
) -> KnowledgeSnapshot:
    known = {c.id for c in concepts}
    items = [i for i in authentic if set(i.concept_ids) <= known]
    for concept_id, gap in sorted(harvest.gaps.items()):
        if concept_id not in known:
            continue
        for slot, raw in gap["result"]["items"]:
            built = generated_item(gap_item_id(concept_id, slot), concept_id, raw, gap["anchors"])
            if isinstance(built, str):
                harvest.report["hidden_gap_items"].append(
                    {"concept_id": concept_id, "reason": built}
                )
            else:
                flagged = built.id in overrides.item_flags
                items.append(built.model_copy(update={"status": "flagged"}) if flagged else built)
    weights = exam_weights(
        [c.id for c in concepts],
        [
            WeightItem(i.origin, i.anchors[0].material_digest, i.points, tuple(i.concept_ids))
            for i in items
            if i.origin != "generated" and i.status == "active"
        ],
        {c.id: c.emphasis for c in concepts},
    )
    built_concepts = [
        Concept(
            id=c.id,
            title=c.title,
            summary=c.summary,
            kind=c.kind,
            anchors=c.anchors,
            prerequisites=c.prerequisites,
            confusable_with=c.confusable_with,
            exam_weight=0.0 if overrides.concepts_not_examined.get(c.id) else weights[c.id][0],
            weight_basis=weights[c.id][1],
            owner_flags=([] if c.anchors else ["no_valid_anchor"])
            + (["not_examined"] if overrides.concepts_not_examined.get(c.id) else []),
        )
        for c in concepts
    ]
    items, history = _revisions(items, previous, known)
    body = {
        "materials": [m.model_dump(mode="json") for m in harvest.materials],
        "concepts": [c.model_dump(mode="json") for c in built_concepts],
        "items": [i.model_dump(mode="json") for i in items],
        "history": [i.model_dump(mode="json") for i in history],
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:10]
    revision = _revision(previous, digest)
    return KnowledgeSnapshot(
        course_id=course_id,
        revision=revision,
        materials=harvest.materials,
        concepts=built_concepts,
        items=sorted(items, key=lambda i: i.id),
        item_history=history,
    )


def _revisions(
    items: list[Item], previous: KnowledgeSnapshot | None, known: set[str]
) -> tuple[list[Item], list[Item]]:
    old = {i.id: i for i in previous.items} if previous else {}
    history = list(previous.item_history) if previous else []
    result = []
    for item in items:
        current, retired = with_revision(item, old.pop(item.id, None))
        result.append(current)
        if retired is not None:
            history.append(retired)
    history += old.values()  # removed items stay resolvable for past evidence
    current = {i.id: i for i in result}
    kept = []
    for entry in history:  # follow concept merges; drop only revisions with no concept left
        concept_ids = [c for c in entry.concept_ids if c in known]
        if not concept_ids and entry.id in current:
            concept_ids = list(current[entry.id].concept_ids)
        if concept_ids:
            kept.append(entry.model_copy(update={"concept_ids": concept_ids}))
    unique = {f"{h.id}@{h.revision}": h for h in kept}
    live = {f"{i.id}@{i.revision}" for i in result}
    return result, sorted(
        (h for key, h in unique.items() if key not in live), key=lambda h: (h.id, h.revision)
    )


def _revision(previous: KnowledgeSnapshot | None, digest: str) -> str:
    if previous is None:
        return f"r0001-{digest}"
    seq, _, old = previous.revision.partition("-")
    if old == digest:
        return previous.revision
    number = int(seq[1:]) if seq[1:].isdigit() else 0
    return f"r{number + 1:04d}-{digest}"
