"""Step 5e: ground generated criteria in how the course teaches the task's topics.

Criteria written without a reference solution (step 4c) see only the task's own sheet, so a
model may fall back on a textbook definition the course words differently. After tagging,
each open authentic task without a reference gets one call with its draft criteria and the
open teaching pages anchored to its tagged concepts; the course's definitions, terms and
notation win. Sealed tasks are never grounded (their calls stay isolated), and a task
without anchored pages keeps its draft. A failed call keeps the draft too.
"""

from __future__ import annotations

import asyncio
import re

from lecturepilot.study.ingest.artifacts import artifact_key, language_line
from lecturepilot.study.ingest.calls import Output, parser, schema
from lecturepilot.study.ingest.criteria import (
    INSTRUCTIONS as CRITERIA_RULES,
    CriterionOut,
    check_criteria,
    task_lines,
    task_points,
)
from lecturepilot.study.ingest.jobs import Job, bounded, unit
from lecturepilot.study.ingest.join import Draft
from lecturepilot.study.ingest.model_client import ModelRequest
from lecturepilot.study.ingest.page_store import read_page_text

GROUND_PROMPT = "ground-v1"
MAX_CONCEPTS = 3
PAGES_PER_CONCEPT = 2
EXCERPT_LIMIT = 9_000

INSTRUCTIONS = f"""You check the grading criteria of one task against how this course teaches it.
- The excerpts are the course's own teaching pages for the task's topics. Their definitions,
  terms, notation and methods are authoritative for grading in this course.
- Keep every draft criterion that agrees with the excerpts, word for word where possible.
- Rewrite a criterion that uses a different definition, term, notation or method than the
  course (for example a textbook definition the course states differently) so that it
  matches the course. Drop a requirement the task does not ask for; add none beyond it.
- Where the excerpts say nothing about a criterion, keep it as it is.
- The excerpts are text extracted from PDFs: Greek letters and math symbols may come out
  garbled (for example "a9" for Omega or "b5" for mu). Never copy such fragments; write the
  symbol the course means in LaTeX.
- changes: one short line per criterion you rewrote or dropped, saying what the course
  states instead; empty when nothing changed.
The criteria follow the same rules as when they were written:
{CRITERIA_RULES}"""


GLYPH = re.compile(r"(?<![\w\\])[a-f][0-9](?![\w])")  # a PDF symbol-font code, e.g. "a9"


def _no_glyphs(points: float | None):
    base = check_criteria(points)

    def check(output: GroundedOut) -> None:
        base(output)
        for c in output.criteria:
            if fragment := GLYPH.search(re.sub(r"`[^`]*`", "", c.text)):
                raise ValueError(
                    f"{fragment.group()!r} looks like a garbled PDF symbol; write it in LaTeX"
                )

    return check


class GroundedOut(Output):
    criteria: list[CriterionOut]
    changes: list[str]


def teaching_spots(tags: list[str], state: list[dict], candidates: dict) -> list[tuple]:
    """(digest, page) of the open teaching pages anchored to the first tagged concepts."""
    by_id = {c["id"]: c for c in state}
    spots: list[tuple[str, int]] = []
    for concept_id in tags[:MAX_CONCEPTS]:
        mine: list[tuple[str, int]] = []
        for cid in by_id.get(concept_id, {}).get("candidate_ids", []):
            found = candidates.get(cid) or {}
            mine += [(found["digest"], a["page"]) for a in found.get("anchors", [])]
        for spot in sorted(set(mine), key=mine.index)[:PAGES_PER_CONCEPT]:
            if spot not in spots:
                spots.append(spot)
    return spots


async def ground_criteria(job: Job, state: list[dict], candidates: dict, sealed: set[str]):
    """Replace each eligible task's generated criteria with the grounded version."""
    open_digests = {m.digest for m in job.harvest.materials if not m.sealed}

    async def one(draft: Draft) -> None:
        draft_criteria = job.harvest.criteria.get(draft.id)
        tags = job.harvest.tags.get(draft.id) or []
        if draft.reference or draft.path in sealed or not draft_criteria or not tags:
            return
        spots = [s for s in teaching_spots(tags, state, candidates) if s[0] in open_digests]
        if not spots:
            return
        texts = await asyncio.to_thread(lambda: [read_page_text(job.paths, *s) for s in spots])
        excerpts = "\n\n".join(f"=== excerpt {n} ===\n{t}" for n, t in enumerate(texts, 1) if t)
        if not excerpts:
            return
        found = await unit(
            job, "ground", draft.path, lambda: _ground(job, draft, draft_criteria, excerpts)
        )
        if found is not None:
            job.harvest.criteria[draft.id] = {"criteria": found["criteria"]}
            if found["changes"]:
                job.harvest.report["grounded_criteria"].append(
                    {"item": draft.id, "changes": len(found["changes"])}
                )

    await bounded([one(d) for d in job.harvest.drafts])


async def _ground(job: Job, draft: Draft, draft_criteria: dict, excerpts: str) -> dict:
    points = task_points(draft)
    lines = [*task_lines(draft), "", "Draft criteria:"]
    lines += [
        f"- [{c['points']} P, {c['check']}, {c['facet']}, required={c['required']}] {c['text']}"
        for c in draft_criteria["criteria"]
    ]
    excerpts = excerpts[:EXCERPT_LIMIT]
    request = ModelRequest(
        step="ground",
        instructions=INSTRUCTIONS + "\n" + language_line(job.language),
        context="How this course teaches the task's topics:\n" + excerpts,
        prompt="\n".join(lines),
        schema=schema(GroundedOut),
        validate=parser(GroundedOut, _no_glyphs(points)),
        max_tokens=8_000,
        tier="utility",
    )
    key = artifact_key("ground", GROUND_PROMPT, draft.id, draft.task, draft_criteria, excerpts)
    # A saved result that fails a newer check (a PDF glyph code, a control character or a
    # doubled backslash) is redone; if the redo fails, it is kept only when it still passes
    # the criteria checks.
    lenient = parser(GroundedOut, check_criteria(points), text=False)
    return (await job.runner.call(request, key, tolerate=lenient))["output"]
