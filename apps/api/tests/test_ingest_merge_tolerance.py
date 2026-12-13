"""A merge reply that drops, repeats or invents candidate ids must not fail the course."""

from __future__ import annotations

import asyncio

from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.study.ingest.merge import merge_candidates
from lecturepilot.study.ingest.paths import KnowledgePaths


class Runner:
    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts: list[str] = []

    async def call(self, request, key):
        self.prompts.append(request.prompt)
        return {"output": request.validate(self.replies.pop(0))}


def group(title, ids, existing=None):
    return {
        "existing_id": existing,
        "title": title,
        "summary": f"About {title}",
        "kind": "concept",
        "candidate_ids": ids,
    }


def candidate(cid, title):
    return {"id": cid, "title": title, "summary": f"S {title}", "kind": "procedure"}


def paths(tmp_path) -> KnowledgePaths:
    knowledge = KnowledgePaths(StorageLayout(tmp_path), "course")
    knowledge.ingest_dir.mkdir(parents=True)
    return knowledge


def test_missing_duplicate_and_unknown_ids_are_repaired(tmp_path):
    candidates = {cid: candidate(cid, t) for cid, t in [("a", "HMM"), ("b", "HMMs"), ("c", "RNN")]}
    runner = Runner(
        [
            # b twice, c missing, z invented
            {"groups": [group("Hidden Markov models", ["a", "b", "z"]), group("Other", ["b"])]},
            # follow-up sees only c
            {"groups": [group("Recurrent networks", ["c"])]},
        ]
    )
    concepts = asyncio.run(merge_candidates(runner, paths(tmp_path), candidates))
    assert len(runner.prompts) == 2 and "- c:" in runner.prompts[1]
    assert "- a:" not in runner.prompts[1]
    owners = {cid: c["title"] for c in concepts for cid in c["candidate_ids"]}
    assert owners == {
        "a": "Hidden Markov models",
        "b": "Hidden Markov models",
        "c": "Recurrent networks",
    }
    assert all(c["candidate_ids"] for c in concepts)


def test_candidates_left_after_the_follow_up_become_their_own_concepts(tmp_path):
    candidates = {cid: candidate(cid, t) for cid, t in [("a", "HMM"), ("c", "RNN")]}
    runner = Runner([{"groups": [group("HMM", ["a"])]}, {"groups": []}])
    concepts = asyncio.run(merge_candidates(runner, paths(tmp_path), candidates))
    rnn = next(c for c in concepts if c["candidate_ids"] == ["c"])
    assert (rnn["title"], rnn["kind"]) == ("RNN", "procedure")
