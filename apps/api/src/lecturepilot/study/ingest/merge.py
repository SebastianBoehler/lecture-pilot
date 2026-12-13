"""Step 5b: merge concept candidates into concepts, incrementally and with stable ids.

The merge state maps each concept id to the candidates it absorbed. New candidates go to one
call per batch that may attach them to an existing concept or create one; existing concepts
keep their ids and titles. Candidates whose file disappeared are dropped, and a concept with
no remaining candidate disappears with them.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from typing import Literal

from lecturepilot.core.durable_files import atomic_write_json
from lecturepilot.study.ingest.artifacts import artifact_key, language_line
from lecturepilot.study.ingest.calls import Output, StepRunner, parser, schema
from lecturepilot.study.ingest.model_client import ModelRequest
from lecturepilot.study.ingest.paths import KnowledgePaths

MERGE_PROMPT = "merge-v2"
MERGE_BATCH = 120

INSTRUCTIONS = """You merge concept candidates extracted from different pages of one course into a
deduplicated list of examinable concepts.
- Candidates describing the same concept (same idea, synonyms, other language, repeated in
  another lecture) belong in one group. So do an example, special case or minor variant and
  the concept it illustrates. Distinct definitions, theorems and methods stay separate; do not
  merge them into a broad topic or chapter.
- If a group is an existing concept, set existing_id to its id (and repeat its title).
  Otherwise existing_id is null and you give a short title, a one-sentence summary and kind,
  in the course language.
- Every new candidate id appears in exactly one group; do not leave any out."""

Kind = Literal["fact", "concept", "procedure", "problem_type"]


class GroupOut(Output):
    existing_id: str | None
    title: str
    summary: str
    kind: Kind
    candidate_ids: list[str]


class MergeOut(Output):
    groups: list[GroupOut]


def concept_id(title: str, taken: set[str]) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "concept"
    base = f"c-{slug}-{hashlib.sha256(title.strip().lower().encode()).hexdigest()[:6]}"
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}-{n}", n + 1
    return candidate


def _state_version(language: str) -> str:
    # Concept titles are written in the course language: another language starts afresh.
    return f"{MERGE_PROMPT}:{language}"


def load_state(paths: KnowledgePaths, language: str = "en") -> list[dict]:
    path = paths.ingest_dir / "concept-state.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return state.get("concepts", []) if state.get("version") == _state_version(language) else []


def save_state(paths: KnowledgePaths, concepts: list[dict], language: str = "en") -> None:
    atomic_write_json(
        paths.ingest_dir / "concept-state.json",
        {"version": _state_version(language), "concepts": concepts},
    )


async def merge_candidates(
    runner: StepRunner,
    paths: KnowledgePaths,
    candidates: dict[str, dict],
    *,
    prune: bool = True,
    language: str = "en",
) -> list[dict]:
    """With `prune=False` (some source windows failed this run) vanished candidates are kept,
    so a transient failure never drops or renumbers concepts."""
    concepts = []
    for concept in await asyncio.to_thread(load_state, paths, language):
        kept = [cid for cid in concept["candidate_ids"] if cid in candidates or not prune]
        if kept:
            concepts.append({**concept, "candidate_ids": kept})
    assigned = {cid for c in concepts for cid in c["candidate_ids"]}
    new = [candidates[cid] for cid in sorted(set(candidates) - assigned)]
    for start in range(0, len(new), MERGE_BATCH):
        batch = new[start : start + MERGE_BATCH]
        concepts = await _merge_batch(runner, concepts, batch, language)
        assigned = {cid for c in concepts for cid in c["candidate_ids"]}
        missed = [c for c in batch if c["id"] not in assigned]
        if missed:  # one follow-up call for ids the model left out
            concepts = await _merge_batch(runner, concepts, missed, language)
        concepts = _own_concepts(concepts, missed)
        await asyncio.to_thread(save_state, paths, concepts, language)
    if not new:
        await asyncio.to_thread(save_state, paths, concepts, language)
    return concepts


async def _merge_batch(
    runner: StepRunner, concepts: list[dict], batch: list[dict], language: str
) -> list[dict]:
    existing = [{"id": c["id"], "title": c["title"], "summary": c["summary"]} for c in concepts]
    ids = [c["id"] for c in batch]

    def check(output: MergeOut) -> None:
        # Ids the model drops, repeats or invents are repaired after the call, not retried.
        known = {c["id"] for c in existing}
        for group in output.groups:
            if group.existing_id is not None and group.existing_id not in known:
                raise ValueError(f"unknown existing_id {group.existing_id}")
            if not group.title.strip():
                raise ValueError("groups need a title")

    context = "Existing concepts:\n" + (
        "\n".join(f"- {c['id']}: {c['title']} — {c['summary']}" for c in existing) or "(none)"
    )
    prompt = f"{language_line(language)}\nNew candidates:\n" + "\n".join(
        f"- {c['id']}: {c['title']} ({c['kind']}) — {c['summary']}" for c in batch
    )
    request = ModelRequest(
        step="merge",
        instructions=INSTRUCTIONS,
        context=context,
        prompt=prompt,
        schema=schema(MergeOut),
        validate=parser(MergeOut, check),
        max_tokens=24_000,
    )
    key = artifact_key(
        "merge",
        MERGE_PROMPT,
        existing,
        [(c["id"], c["title"], c["summary"]) for c in batch],
        language,
    )
    output = (await runner.call(request, key))["output"]
    result = [dict(c) for c in concepts]
    by_id = {c["id"]: c for c in result}
    by_title = {_norm(c["title"]): c for c in result}
    taken = set(by_id)
    unclaimed = set(ids)
    for group in output["groups"]:
        members = [cid for cid in group["candidate_ids"] if cid in unclaimed]
        unclaimed -= set(members)  # a repeated id stays with its first group
        if not members:
            continue
        group = {**group, "candidate_ids": members}
        # A new group that repeats a known title joins that concept instead of duplicating it.
        target = by_id.get(group["existing_id"] or "") or by_title.get(_norm(group["title"]))
        if target is None:
            target = {
                "id": concept_id(group["title"], taken),
                "title": group["title"].strip(),
                "summary": group["summary"].strip(),
                "kind": group["kind"],
                "candidate_ids": [],
            }
            taken.add(target["id"])
            by_id[target["id"]] = target
            by_title[_norm(target["title"])] = target
            result.append(target)
        target["candidate_ids"] = sorted({*target["candidate_ids"], *group["candidate_ids"]})
    return result


def _norm(title: str) -> str:
    return " ".join(title.lower().split())


def _own_concepts(concepts: list[dict], candidates: list[dict]) -> list[dict]:
    """Candidates no merge call placed become concepts of their own, never silently dropped."""
    assigned = {cid for c in concepts for cid in c["candidate_ids"]}
    taken = {c["id"] for c in concepts}
    result = list(concepts)
    for candidate in candidates:
        if candidate["id"] in assigned:
            continue
        concept = {
            "id": concept_id(candidate["title"], taken),
            "title": candidate["title"].strip(),
            "summary": candidate["summary"].strip(),
            "kind": candidate["kind"],
            "candidate_ids": [candidate["id"]],
        }
        taken.add(concept["id"])
        result.append(concept)
    return result
