"""Benchmark cases for the rubric grader: learner answers whose correct verdicts are known.

For each sampled item, a strong author model writes five answers in the course language, each
built to a plan: `full` (meets every criterion, own words), `sloppy` (meets every criterion,
typed in a hurry), `omit` (leaves one chosen criterion out), `wrong` (states one chosen
criterion as a typical misconception) and `surface` (the right terms, nothing correct). The
author labels every criterion; a label that contradicts the plan is rejected and retried.
Gold labels are by construction and get adjudicated where strong graders disagree.

Items from sealed papers never leave this machine through this script.
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

FORMS = {"explain", "free_response", "derivation", "recall"}
VARIANTS = ("full", "sloppy", "omit", "wrong", "surface")

AUTHOR_INSTRUCTIONS = """You write realistic student answers for a grading benchmark.
You get one exam task with its rubric (idea units), maybe a reference solution, and the
course's own teaching pages, which are authoritative for definitions and notation.
Write exactly the requested variants, each as the student's typed answer (Markdown, LaTeX
math allowed), in the requested language and about as long as a real exam answer:
- full: meets every criterion, in the student's own words: never copy the rubric or the
  reference wording; use equivalent phrasing or notation where natural.
- sloppy: meets every criterion, but typed in a hurry: abbreviations, plain-text math
  (P(A)=|A|/|Omega|), small typos, no formatting. Still correct in substance.
- omit: meets every criterion except the one named for it, which it leaves out completely
  (no hint of that idea anywhere); everything it does say is correct.
- wrong: meets every criterion except the one named for it, where it confidently states a
  specific, plausible misconception (a typical student error) instead of the correct idea.
- surface: uses the topic's key terms and notation confidently, but its claims are wrong or
  empty, so that it meets no criterion.
Then label every criterion of every variant met or unmet, judged honestly against the
course's definitions. A criterion is met only if the answer clearly shows that idea unit."""


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LabelOut(_Out):
    criterion_id: str
    outcome: Literal["met", "unmet"]


class AnswerOut(_Out):
    variant: Literal["full", "sloppy", "omit", "wrong", "surface"]
    answer: str
    labels: list[LabelOut]


class CasesOut(_Out):
    answers: list[AnswerOut]


def sample_items(snapshot, count: int, seed: int) -> list:
    """Unsealed items with a rubric of two or more criteria, half with a reference solution
    where the course has them, spread over as many topics as possible."""
    sealed = {m.digest for m in snapshot.materials if m.sealed}
    pool = [
        i
        for i in snapshot.items
        if i.status == "active"
        and i.form in FORMS
        and len(i.private.criteria) >= 2
        and not any(a.material_digest in sealed for a in i.anchors)
    ]
    rng = random.Random(seed)
    rng.shuffle(pool)
    with_ref = [i for i in pool if i.private.reference or i.private.worked_solution]
    without = [i for i in pool if not (i.private.reference or i.private.worked_solution)]
    picked, topics = [], set()
    for group, quota in ((with_ref, count // 2), (without, count - count // 2)):
        fresh = [i for i in group if not set(i.concept_ids) & topics]
        for item in (fresh + [i for i in group if i not in fresh])[:quota]:
            picked.append(item)
            topics.update(item.concept_ids)
    return picked


def plan(item, seed: int) -> dict[str, str]:
    """The criterion each of `omit` and `wrong` breaks: distinct required ones if possible."""
    required = [c.id for c in item.private.criteria if c.required] or [
        c.id for c in item.private.criteria
    ]
    rng = random.Random(f"{seed}:{item.id}")
    omit = rng.choice(required)
    rest = [c for c in required if c != omit] or required
    return {"omit": omit, "wrong": rng.choice(rest)}


def gold_check(item, broken: dict[str, str]):
    ids = sorted(c.id for c in item.private.criteria)

    def check(output: dict) -> dict:
        parsed = CasesOut.model_validate(output)
        if sorted(a.variant for a in parsed.answers) != sorted(VARIANTS):
            raise ValueError(f"write each variant once: {', '.join(VARIANTS)}")
        for answer in parsed.answers:
            labels = {label.criterion_id: label.outcome for label in answer.labels}
            if sorted(labels) != ids or len(answer.labels) != len(ids):
                raise ValueError(f"{answer.variant}: label each criterion once: {ids}")
            if answer.variant in ("full", "sloppy") and set(labels.values()) != {"met"}:
                raise ValueError(f"{answer.variant} must meet every criterion")
            if answer.variant in broken and labels[broken[answer.variant]] != "unmet":
                raise ValueError(f"{answer.variant} must leave {broken[answer.variant]} unmet")
            if answer.variant == "surface" and "met" in labels.values():
                raise ValueError("surface must meet no criterion")
        return parsed.model_dump()

    return check


def author_call(item, teaching: str, language: str, broken: dict[str, str]):
    from lecturepilot.llm.provider_json_schema import provider_json_schema
    from lecturepilot.study_api.grader import grade_context
    from lecturepilot.study_api.model_seam import StudyCall

    prompt = (
        f"Language: {language}\n"
        f"omit leaves out: {broken['omit']}\nwrong misstates: {broken['wrong']}\n"
        f"Variants: {', '.join(VARIANTS)}"
    )
    return StudyCall(
        stage="bench.author",
        instructions=AUTHOR_INSTRUCTIONS,
        context=grade_context(item, teaching),
        prompt=prompt,
        schema=provider_json_schema(CasesOut),
        validate=gold_check(item, broken),
        max_tokens=16_000,
    )


async def build_cases(store, course_id: str, author, count: int, seed: int, out: Path) -> list:
    """Write `cases.jsonl` (one line per answer) and return the cases; reuses an existing
    file, so a rerun never pays for authoring twice."""
    import asyncio

    from lecturepilot.study_api.grade_teaching import teaching_context

    if out.exists():
        return [json.loads(line) for line in out.read_text().splitlines() if line]
    snapshot = store.require_snapshot(course_id)
    language = store.course(course_id).language or "de"
    gate = asyncio.Semaphore(4)

    async def one(item) -> list[dict]:
        teaching = teaching_context(store, course_id, item)
        broken = plan(item, seed)
        async with gate:
            try:
                reply = await author.complete(author_call(item, teaching, language, broken))
            except Exception as error:  # an item the author cannot satisfy is skipped
                print(f"  skip {item.id}: {type(error).__name__}")
                return []
        return [
            {
                "case": f"{item.id}:{a['variant']}",
                "item": item.id,
                "revision": item.revision,
                "variant": a["variant"],
                "broken": broken.get(a["variant"]),
                "answer": a["answer"],
                "gold": {label["criterion_id"]: label["outcome"] for label in a["labels"]},
            }
            for a in reply.output["answers"]
        ]

    items = sample_items(snapshot, count, seed)
    groups = await asyncio.gather(*(one(item) for item in items))
    cases = [case for group in groups for case in group]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases))
    return cases
