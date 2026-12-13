"""Step 5d: tag items to concepts in batches, using only the items' visible text.

Each item's tags are saved under a key of its visible text and the concept list, so adding a
sheet only tags the new items, and a changed concept list retags everything once.
"""

from __future__ import annotations

from lecturepilot.study.ingest.artifacts import artifact_key, text_digest
from lecturepilot.study.ingest.calls import Output, StepRunner, parser, schema
from lecturepilot.study.ingest.glossary import glossary_lines, used_in
from lecturepilot.study.ingest.join import Draft
from lecturepilot.study.ingest.model_client import ModelExecutionError, ModelRequest

TAG_PROMPT = "tags-v1"
TAG_BATCH = 10

INSTRUCTIONS = """You tag exam and exercise tasks with the course concepts they test.
- For each task give 1 to 3 concept ids from the list, most central first: the concepts a
  student must know or apply to solve it. Use only listed ids.
- Every task ref appears exactly once."""


class TagOut(Output):
    item_ref: str
    concept_ids: list[str]


class TagsOut(Output):
    tags: list[TagOut]


def concept_listing(concepts: list[dict]) -> list[tuple[str, str, str]]:
    return [(c["id"], c["title"], c["summary"]) for c in concepts]


def tag_key(draft: Draft, listing: list, glossary: dict[str, str] | None = None) -> str:
    # Glossary terms join the key only when the task uses one, so other tags stay cached.
    terms = used_in(draft.visible_text, glossary or {})
    extra = (terms,) if terms else ()
    return artifact_key(
        "tag", TAG_PROMPT, draft.id, text_digest(draft.visible_text), listing, *extra
    )


def _task_text(draft: Draft, glossary: dict[str, str]) -> str:
    terms = used_in(draft.visible_text, glossary)
    if not terms:
        return draft.visible_text
    return f"{draft.visible_text}\n(Abbreviations in this course: {glossary_lines(terms)})"


async def tag_items(
    runner: StepRunner,
    drafts: list[Draft],
    concepts: list[dict],
    glossary: dict[str, str] | None = None,
    into: dict[str, list[str]] | None = None,
) -> dict[str, list[str]]:
    """Tag drafts; every cached or fresh tag lands in `into` even if a later task fails."""
    glossary = glossary or {}
    listing = concept_listing(concepts)
    tags: dict[str, list[str]] = {} if into is None else into
    pending = []
    for draft in sorted(drafts, key=lambda d: d.id):
        found = await runner.cached("tag", tag_key(draft, listing, glossary))
        if found is None:
            pending.append(draft)
        else:
            tags[draft.id] = found["concept_ids"]

    async def keep(batch: list[Draft]) -> None:
        for ref, ids in (await _tag_batch(runner, batch, listing, glossary)).items():
            draft = next(d for d in batch if d.id == ref)
            await runner.put("tag", tag_key(draft, listing, glossary), {"concept_ids": ids})
            tags[ref] = ids

    for start in range(0, len(pending), TAG_BATCH):
        batch = pending[start : start + TAG_BATCH]
        try:
            await keep(batch)
        except (ModelExecutionError, ValueError):
            if len(batch) == 1:
                raise
            # One bad task must not cost its neighbours their tags: retry each on its own and
            # keep every success before reporting the first failure.
            failed: Exception | None = None
            for draft in batch:
                try:
                    await keep([draft])
                except (ModelExecutionError, ValueError) as exc:
                    failed = failed or exc
            if failed is not None:
                raise failed
    return tags


async def _tag_batch(
    runner: StepRunner, batch: list[Draft], listing: list, glossary: dict[str, str]
) -> dict[str, list[str]]:
    known = {cid for cid, _, _ in listing}
    refs = [d.id for d in batch]

    def check(output: TagsOut) -> None:
        if sorted(t.item_ref for t in output.tags) != sorted(refs):
            raise ValueError("tag every listed task ref exactly once")
        for tag in output.tags:
            # Unlisted ids and extras beyond three are dropped below; only a task with no
            # listed concept at all needs another answer.
            if not any(cid in known for cid in tag.concept_ids):
                raise ValueError(f"{tag.item_ref}: give 1-3 listed concept ids")

    texts = [_task_text(d, glossary) for d in batch]
    prompt = "Tasks:\n\n" + "\n\n".join(f"[{d.id}]\n{t}" for d, t in zip(batch, texts))
    request = ModelRequest(
        step="tag",
        instructions=INSTRUCTIONS,
        context="Concepts:\n" + "\n".join(f"- {i}: {t} — {s}" for i, t, s in listing),
        prompt=prompt,
        schema=schema(TagsOut),
        validate=parser(TagsOut, check),
        max_tokens=8_000,
        tier="utility",
    )
    key = artifact_key("tag-batch", TAG_PROMPT, refs, [text_digest(t) for t in texts], listing)
    output = (await runner.call(request, key))["output"]
    return {
        t["item_ref"]: [cid for cid in dict.fromkeys(t["concept_ids"]) if cid in known][:3]
        for t in output["tags"]
    }
