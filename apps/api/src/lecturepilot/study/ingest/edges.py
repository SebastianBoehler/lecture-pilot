"""Step 5c: prerequisite and confusable edges, then deterministic DAG validation.

Edges are accepted in the order the model ranked them; an edge that would close a cycle is
quarantined with the cycle as its reason. Unknown ids, self edges and duplicates are dropped
with a recorded reason too.
"""

from __future__ import annotations

from lecturepilot.study.ingest.artifacts import artifact_key
from lecturepilot.study.ingest.calls import Output, StepRunner, parser, schema
from lecturepilot.study.ingest.model_client import ModelRequest

EDGES_PROMPT = "edges-v1"

INSTRUCTIONS = """You relate the concepts of one course.
- prerequisites: concept_id directly requires understanding requires_id first. Only direct,
  necessary prerequisites; no transitive shortcuts. Most important edges first.
- confusables: pairs students commonly mix up (similar notation, look-alike procedures,
  opposite cases, near-identical names).
- Use only the listed ids. Keep reasons short."""


class PrereqOut(Output):
    concept_id: str
    requires_id: str
    reason: str


class ConfusableOut(Output):
    a_id: str
    b_id: str
    reason: str


class EdgesOut(Output):
    prerequisites: list[PrereqOut]
    confusables: list[ConfusableOut]


async def propose_edges(runner: StepRunner, concepts: list[dict]) -> dict:
    listing = [(c["id"], c["title"], c["summary"]) for c in concepts]
    request = ModelRequest(
        step="edges",
        instructions=INSTRUCTIONS,
        context="Concepts:\n" + "\n".join(f"- {i}: {t} — {s}" for i, t, s in listing),
        prompt="Return the prerequisite and confusable edges.",
        schema=schema(EdgesOut),
        validate=parser(EdgesOut),
        max_tokens=16_000,
    )
    return (await runner.call(request, artifact_key("edges", EDGES_PROMPT, listing)))["output"]


def build_dag(
    concept_ids: list[str], prerequisites: list[tuple[str, str]]
) -> tuple[dict[str, list[str]], list[dict]]:
    """Accept (concept, requires) edges in order; quarantine those that would close a cycle."""
    known = set(concept_ids)
    graph: dict[str, list[str]] = {cid: [] for cid in concept_ids}
    rejected: list[dict] = []
    for source, target in prerequisites:
        reason = None
        if source not in known or target not in known:
            reason = "unknown concept id"
        elif source == target:
            reason = "self prerequisite"
        elif target in graph[source]:
            reason = "duplicate edge"
        else:
            path = _path(graph, target, source)
            if path is not None:
                reason = "would close cycle: " + " -> ".join([source, *path])
        if reason is None:
            graph[source].append(target)
        else:
            rejected.append({"concept_id": source, "requires_id": target, "reason": reason})
    return graph, rejected


def confusable_pairs(concept_ids: list[str], pairs: list[tuple[str, str]]) -> dict[str, list[str]]:
    known = set(concept_ids)
    result: dict[str, list[str]] = {cid: [] for cid in concept_ids}
    for a, b in pairs:
        if a in known and b in known and a != b:
            low, high = sorted((a, b))
            if high not in result[low]:
                result[low].append(high)
    return result


def _path(graph: dict[str, list[str]], start: str, goal: str) -> list[str] | None:
    """A prerequisite path start -> ... -> goal, if one exists."""
    stack: list[tuple[str, list[str]]] = [(start, [start])]
    seen = {start}
    while stack:
        node, path = stack.pop()
        if node == goal:
            return path
        for nxt in graph.get(node, []):
            if nxt not in seen:
                seen.add(nxt)
                stack.append((nxt, [*path, nxt]))
    return None
