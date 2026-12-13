"""Deterministic concept assembly: owner merges and renames, valid anchors, DAG, weights."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from lecturepilot.study.ingest.anchors import quote_on_page
from lecturepilot.study.ingest.edges import build_dag, confusable_pairs
from lecturepilot.study.ingest.records import Overrides
from lecturepilot.study.items import Anchor


@dataclass
class ResolvedConcept:
    id: str
    title: str
    summary: str
    kind: str
    candidate_ids: list[str]
    anchors: list[Anchor] = field(default_factory=list)
    emphasis: float = 0.0
    prerequisites: list[str] = field(default_factory=list)
    confusable_with: list[str] = field(default_factory=list)


def merge_target(concept_id: str, merges: dict[str, str], known: set[str]) -> str:
    seen = {concept_id}
    current = concept_id
    while current in merges and merges[current] in known and merges[current] not in seen:
        current = merges[current]
        seen.add(current)
    return current


def resolve_concepts(
    state: list[dict],
    candidates: dict[str, dict],
    overrides: Overrides,
    sealed_digests: set[str],
    page_text: Callable[[str, int], str | None],
    report: dict,
) -> tuple[list[ResolvedConcept], dict[str, str]]:
    """Return concepts after owner edits and an id map old -> surviving id."""
    known = {c["id"] for c in state}
    remap = {c["id"]: merge_target(c["id"], overrides.concept_merges, known) for c in state}
    by_id: dict[str, ResolvedConcept] = {}
    for concept in sorted(state, key=lambda c: remap[c["id"]] != c["id"]):
        target = remap[concept["id"]]
        resolved = by_id.get(target)
        if resolved is None:
            resolved = by_id[target] = ResolvedConcept(
                id=target,
                title=overrides.concept_titles.get(target, concept["title"]),
                summary=concept["summary"],
                kind=concept["kind"],
                candidate_ids=[],
            )
        resolved.candidate_ids += concept["candidate_ids"]
    for resolved in by_id.values():
        seen: set[tuple[str, int]] = set()
        for cid in sorted(set(resolved.candidate_ids)):
            candidate = candidates.get(cid)
            if candidate is None or candidate["digest"] in sealed_digests:
                continue
            resolved.emphasis += candidate["emphasis"]
            for anchor in candidate["anchors"]:
                spot = (candidate["digest"], anchor["page"])
                text = page_text(*spot)
                if text is None or not quote_on_page(anchor["quote"], text):
                    report["rejected_anchors"].append(
                        {
                            "concept_id": resolved.id,
                            "digest": spot[0],
                            "page": spot[1],
                            "reason": "quote not found on the cited page",
                        }
                    )
                elif spot not in seen:
                    seen.add(spot)
                    resolved.anchors.append(Anchor(material_digest=spot[0], page=spot[1]))
    return sorted(by_id.values(), key=lambda c: c.id), remap


def apply_edges(
    concepts: list[ResolvedConcept], edges: dict | None, remap: dict[str, str], report: dict
) -> None:
    if not edges:
        return
    ids = [c.id for c in concepts]
    prereqs = [
        (remap.get(e["concept_id"], e["concept_id"]), remap.get(e["requires_id"], e["requires_id"]))
        for e in edges["prerequisites"]
    ]
    graph, rejected = build_dag(ids, prereqs)
    report["quarantined_edges"] += [r for r in rejected if r["reason"] != "duplicate edge"]
    pairs = confusable_pairs(
        ids,
        [
            (remap.get(e["a_id"], e["a_id"]), remap.get(e["b_id"], e["b_id"]))
            for e in edges["confusables"]
        ],
    )
    for concept in concepts:
        concept.prerequisites = graph[concept.id]
        concept.confusable_with = pairs[concept.id]
