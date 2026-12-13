"""Subject areas: one tool-free structured call that groups a course's topics.

The call sees only public concept titles and summaries (concepts come from open teaching
material, never from a sealed paper) and the course language. Topics are sent as short
references (C1, C2, ...) so the reply stays small; the server checks that every topic lands
in exactly one area and maps the references back to concept ids.
"""

from __future__ import annotations

import hashlib
import re

from pydantic import BaseModel, ConfigDict

from lecturepilot.llm.provider_json_schema import provider_json_schema
from lecturepilot.study.ingest.artifacts import language_line
from lecturepilot.study.knowledge import Concept
from lecturepilot.study_api.model_seam import StudyCall

MAX_AREAS = 8
SUMMARY_CHARS = 140

INSTRUCTIONS = """You group the topics of one university course into its main subject areas, the
parts a student would name when describing the course (for example its chapters or fields).
- Use 3 to 8 areas (fewer only when the course has very few topics). Each title has 1 to 3
  words in the course language. Titles are distinct.
- Put every topic reference in exactly one area. Keep areas meaningful: no area for course
  organisation and no catch-all area unless a few topics truly fit nowhere else."""


class AreaOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    topics: list[str]


class AreasOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    areas: list[AreaOut]


def area_id(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:32] or "area"
    return f"a-{slug}-{hashlib.sha256(title.strip().lower().encode()).hexdigest()[:6]}"


def _refs(concepts: list[Concept]) -> dict[str, str]:
    return {f"C{n}": c.id for n, c in enumerate(sorted(concepts, key=lambda c: c.id), start=1)}


def assemble_areas(output: AreasOut, refs: dict[str, str]) -> dict:
    """`{areas: [{id, title, concept_ids}], missing: [ref]}` (ValueError names what to fix).

    Unknown references are dropped and a repeated one stays in its first area; topics the
    reply left out go to one follow-up call (`assign_call`)."""
    limit = min(MAX_AREAS, len(refs))
    if not 1 <= len(output.areas) <= limit:
        raise ValueError(f"use 1 to {limit} areas")
    seen: set[str] = set()
    areas: list[dict] = []
    for area in output.areas:
        title = " ".join(area.title.split())
        if not title or len(title) > 60:
            raise ValueError("every area needs a title of at most 60 characters")
        if title.lower() in {a["title"].lower() for a in areas}:
            raise ValueError(f"area titles must be distinct: {title}")
        members = [r for r in dict.fromkeys(area.topics) if r in refs and r not in seen]
        seen.update(members)
        areas.append(
            {"id": area_id(title), "title": title, "concept_ids": [refs[r] for r in members]}
        )
    return {"areas": areas, "missing": [ref for ref in refs if ref not in seen]}


class AssignmentOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str
    area: str


class AssignOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assignments: list[AssignmentOut]


def _topic_lines(refs: dict[str, str], by_id: dict[str, Concept]) -> list[str]:
    lines = []
    for ref, cid in refs.items():
        concept = by_id[cid]
        summary = " ".join(concept.summary.split())[:SUMMARY_CHARS]
        lines.append(f"- {ref}: {concept.title} — {summary}")
    return lines


def areas_call(concepts: list[Concept], language: str) -> StudyCall:
    refs = _refs(concepts)
    by_id = {c.id: c for c in concepts}

    def check(output: dict) -> dict:
        return assemble_areas(AreasOut.model_validate(output), refs)

    return StudyCall(
        stage="study.areas",
        instructions=INSTRUCTIONS,
        context="\n".join([language_line(language), "Topics:", *_topic_lines(refs, by_id)]),
        prompt="Group the topics into subject areas.",
        schema=provider_json_schema(AreasOut),
        validate=check,
        max_tokens=12_000,
    )


def assign_call(
    concepts: list[Concept], areas: list[dict], missing: list[str], language: str
) -> StudyCall:
    """Place the topics the grouping reply left out into the existing areas."""
    refs = _refs(concepts)
    by_id = {c.id: c for c in concepts}
    left = {ref: refs[ref] for ref in missing}
    titles = {a["title"] for a in areas}

    def check(output: dict) -> dict:
        parsed = AssignOut.model_validate(output)
        found: dict[str, str] = {}
        for row in parsed.assignments:
            if row.topic in left and row.area in titles:
                found.setdefault(row.topic, row.area)
        absent = [ref for ref in left if ref not in found]
        if absent:
            raise ValueError("assign each listed topic to a listed area: " + ", ".join(absent))
        return {"assignments": {left[ref]: title for ref, title in found.items()}}

    context = [language_line(language), "Areas:", *(f"- {t}" for t in sorted(titles)), "Topics:"]
    return StudyCall(
        stage="study.areas",
        instructions="Assign each listed course topic to the one listed area it belongs to. "
        "Use the area titles exactly as listed.",
        context="\n".join([*context, *_topic_lines(left, by_id)]),
        prompt="Assign the topics.",
        schema=provider_json_schema(AssignOut),
        validate=check,
        max_tokens=6_000,
    )


async def build_areas(models, concepts: list[Concept], language: str) -> tuple[list[dict], str]:
    """Grouping call, plus one follow-up call when it left topics out."""
    reply = await models.structured.complete(areas_call(concepts, language))
    areas, missing = reply.output["areas"], reply.output["missing"]
    if missing:
        follow = await models.structured.complete(assign_call(concepts, areas, missing, language))
        for concept_id, title in follow.output["assignments"].items():
            next(a for a in areas if a["title"] == title)["concept_ids"].append(concept_id)
    areas = [{**a, "concept_ids": sorted(a["concept_ids"])} for a in areas if a["concept_ids"]]
    return areas, reply.model
