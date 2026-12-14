"""Step 5c: prerequisite and confusable edges, then deterministic DAG validation.

Every concept is asked about (coverage, in batches), with the list in teaching order
(`study.course_order`) so the model sees how the course builds up.

Edges pointing back to an earlier topic are accepted first; an edge that would close a cycle is
quarantined with the cycle as its reason. Unknown ids, self edges and duplicates are dropped
with a recorded reason too.
"""

from __future__ import annotations

from lecturepilot.llm.model_client import ModelExecutionError
from lecturepilot.study.ingest.artifacts import artifact_key
from lecturepilot.study.ingest.calls import Output, StepRunner, parser, schema
from lecturepilot.study.ingest.model_client import ModelRequest

EDGES_PROMPT = "edges-v2"
EDGE_BATCH = 40  # target concepts per call; every call sees the whole list

INSTRUCTIONS = """You map how the topics of one course build on each other, so a learner meets
them in a workable order. The list is in the course's teaching order; [where] is where a topic
is first taught.
- links: one entry for every target topic. requires = the listed topics a student must already
  understand to follow it: its direct prerequisites, usually 1 to 3 and usually taught earlier.
  Count the foundations it uses (the definitions, the distribution a method assumes, the
  estimator an interval is built on). Do not count topics that are merely related or nearby,
  and no transitive shortcuts (A needs B, B needs C: list only B for A). requires is empty
  only for a topic that builds on nothing else in this course.
- confusables: pairs with a target topic that students commonly mix up (similar notation,
  look-alike procedures, opposite cases, near-identical names).
- Use only the listed ids. Keep reasons short."""


class LinkOut(Output):
    concept_id: str
    requires: list[str]
    reason: str


class ConfusableOut(Output):
    a_id: str
    b_id: str
    reason: str


class EdgesOut(Output):
    links: list[LinkOut]
    confusables: list[ConfusableOut]


def _coverage(targets: list[str]):
    def check(out: EdgesOut) -> None:
        answered = {link.concept_id for link in out.links}
        missing = [t for t in targets if t not in answered]
        if missing:
            raise ValueError(f"give one links entry per target; missing {missing[:5]}")

    return check


async def propose_edges(runner: StepRunner, concepts: list[dict]) -> dict:
    """Prerequisite and confusable edges for `concepts` (dicts with id, title, summary and an
    optional `where` label), given in teaching order. Every concept gets its own answer, in
    batches; a failed batch is retried in halves, and a part that still fails loses only its
    own edges (recorded on the step). Unknown ids are left to the DAG check, which records
    them. Edges pointing back to an earlier topic come first, so the DAG check keeps those."""
    listing = [(c["id"], c["title"], c["summary"], c.get("where") or "") for c in concepts]
    context = "Concepts:\n" + "\n".join(
        f"- {i}: {t} — {s}" + (f" [{w}]" if w else "") for i, t, s, w in listing
    )
    links: dict[str, LinkOut] = {}
    confusables: list[dict] = []
    failures: list[str] = []

    async def ask(targets: list[str]) -> None:
        request = ModelRequest(
            step="edges",
            instructions=INSTRUCTIONS,
            context=context,
            prompt="Targets: " + ", ".join(targets) + "\nReturn their links and confusables.",
            schema=schema(EdgesOut),
            validate=parser(EdgesOut, _coverage(targets)),
            max_tokens=12_000,
        )
        try:
            out = await runner.call(request, artifact_key("edges", EDGES_PROMPT, listing, targets))
        except (ModelExecutionError, ValueError) as exc:
            if len(targets) > 1:
                half = len(targets) // 2
                await ask(targets[:half])
                await ask(targets[half:])
            else:
                failures.append(f"edges for {targets[0]}: {exc}"[:200])
            return
        for link in out["output"]["links"]:
            if link["concept_id"] in targets:
                links.setdefault(link["concept_id"], LinkOut.model_validate(link))
        confusables.extend(out["output"]["confusables"])

    for start in range(0, len(listing), EDGE_BATCH):
        await ask([i for i, *_ in listing[start : start + EDGE_BATCH]])
    if failures:
        if not links:
            raise ModelExecutionError(failures[0])
        meter = runner.step("edges")
        meter.errors = [*meter.errors, *failures][-20:]
    order = {i: n for n, (i, *_) in enumerate(listing)}
    prerequisites = [
        {"concept_id": link.concept_id, "requires_id": r, "reason": link.reason}
        for link in links.values()
        for r in link.requires
    ]
    prerequisites.sort(key=lambda e: order.get(e["requires_id"], 0) > order[e["concept_id"]])
    return {"prerequisites": prerequisites, "confusables": confusables}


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
