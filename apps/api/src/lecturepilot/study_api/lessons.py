"""Lesson generation: one tool-free structured call over open excerpts and public item fields.

Context: the concept, up to six open pages that anchor it (else the best search hits), never
sealed, solution or past-exam pages, and up to six candidate checks. Candidates are active,
non-past-exam items that leave fresh checks for the family or topic. Generated items come first. Inline checks run in
`lesson` mode, which caps their evidence at `supported`.

The backend validates the output: a component with a bad form or payload, or a repeated
check, is left out (components are optional practice); sources must be among the excerpts, no fences or external links in prose, and no private solution
text of the concept's items. It then assembles canvas Markdown with `:::component` fences
whose ids hash the component's type and item (stable across regeneration).
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass

from fastapi import HTTPException

from lecturepilot.llm.provider_json_schema import provider_json_schema
from lecturepilot.study.items import Item
from lecturepilot.study.knowledge import Concept
from lecturepilot.study_api.explainer import explainer_text
from lecturepilot.study_api.help_content import leaks, private_lines
from lecturepilot.study_api.learner_brief import learner_brief
from lecturepilot.study_api.lesson_models import ITEM_FORMS, ComponentOut, LessonOut
from lecturepilot.study_api.lesson_models import component_payload, fence
from lecturepilot.study.plan_reserve import spare_for_teaching
from lecturepilot.study_api.model_seam import StudyCall
from lecturepilot.study_api.page_access import open_materials, read_visible, search_pages
from lecturepilot.study_api.store import StudyStore
from lecturepilot.study_api.teaching import INSTRUCTIONS

log = logging.getLogger(__name__)
MAX_PAGES = 6
MAX_CANDIDATES = 6
PAGE_CHARS = 3_500
CHECK_FORMS = set().union(*ITEM_FORMS.values())
_LINK = re.compile(r"\]\(\s*(?!#)[a-z][a-z0-9+.-]*:", re.IGNORECASE)


@dataclass(frozen=True)
class Excerpt:
    material_digest: str
    page: int
    path: str
    text: str


@dataclass(frozen=True)
class LessonInputs:
    concept: Concept
    language: str
    excerpts: list[Excerpt]
    candidates: dict[str, Item]
    guarded: list[Item]  # every item of the concept whose solution must not appear
    revision: str
    learner: str = ""  # learner_brief(): after the cache boundary
    request: str = ""  # the learner's wish for this version ("explain integrals first")
    contrasts: tuple[str, ...] = ()
    focus: tuple[str, ...] = ()  # candidates checking a facet the learner failed (after it)


def concept_excerpts(
    store: StudyStore, course_id: str, concept: Concept, roles: set[str] | None = None
) -> list[Excerpt]:
    """Open pages anchoring the concept (else search hits); `roles` narrows the materials."""
    materials = {
        m.digest: m
        for m in open_materials(store, course_id)
        if m.role != "past_exam" and (roles is None or m.role in roles)
    }
    pages = [(a.material_digest, a.page) for a in concept.anchors if a.material_digest in materials]
    if len(pages) < 2:
        try:
            hits = search_pages(store, course_id, f"{concept.title} {concept.summary}").hits
        except HTTPException:
            hits = []
        pages += [(h.material_digest, h.page) for h in hits]
    out: list[Excerpt] = []
    for digest, page in dict.fromkeys(pages):
        if digest not in materials or len(out) == MAX_PAGES:
            continue
        try:
            text = read_visible(store, course_id, digest, page)
        except HTTPException:
            continue
        if text.strip():
            out.append(Excerpt(digest, page, materials[digest].path, text[:PAGE_CHARS]))
    return out


def lesson_inputs(
    store: StudyStore, course_id: str, concept_id: str, request: str = ""
) -> LessonInputs:
    snapshot = store.require_snapshot(course_id)
    concept = snapshot.concept(concept_id)
    if concept is None:
        raise HTTPException(404, "Concept not found.")
    state = store.state(course_id)
    seen = {a.item_id for a in state.attempts} | set(state.exposed_items)
    busy = {a.item_id for a in state.open_attempts()}
    guarded = [i for i in snapshot.items if i.status == "active" and concept_id in i.concept_ids]
    active = [
        i for i in snapshot.items if i.status == "active" and not state.is_flagged(i.id, i.revision)
    ]
    pool = {i.id: i for i in active if i.id not in seen}
    fresh = Counter(i.family_id for i in pool.values())
    candidates = [i for i in active if concept_id in i.concept_ids]
    usable: list[Item] = []
    ordered = sorted(candidates, key=lambda i: (i.origin != "generated", i.id in seen, i.id))
    for item in ordered:
        if item.origin == "past_exam" or item.form not in CHECK_FORMS or item.id in busy:
            continue
        if item.id not in seen:
            if fresh[item.family_id] <= 1 and not spare_for_teaching(
                item, list(pool.values()), before_attempt=True
            ):
                continue
            pool.pop(item.id)
            fresh[item.family_id] -= 1
        usable.append(item)
        if len(usable) == MAX_CANDIDATES:
            break
    excerpts = concept_excerpts(store, course_id, concept)
    if not excerpts:
        raise HTTPException(409, "No open course pages cover this topic yet.")
    weak = state.weak_facets([concept_id])
    contrasts = snapshot.confusable(concept_id)
    return LessonInputs(
        concept=concept,
        language=store.course(course_id).language,
        excerpts=excerpts,
        candidates={i.id: i for i in usable},
        guarded=guarded,
        revision=snapshot.revision,
        learner=learner_brief(store, course_id, concept),
        request=request,
        contrasts=tuple(c.title for c in snapshot.concepts if c.id in contrasts),
        focus=tuple(i.id for i in usable if i.facets & weak),
    )


def _context(inputs: LessonInputs) -> str:
    concept = inputs.concept
    lines = [
        f"Course language: {inputs.language}",
        f"Topic: {concept.title} ({concept.kind})",
        concept.summary,
        "",
        "Course excerpts:",
    ]
    if inputs.contrasts:
        lines += [
            "Compare two similar cases. Ask which method applies before revealing the deciding feature. "
            "Use a predict_reveal and contrast with one of these topics only when supported by the excerpts: "
            + ", ".join(inputs.contrasts)
        ]
    for e in inputs.excerpts:
        lines += [f"--- material_digest={e.material_digest} page={e.page} ({e.path})", e.text]
    lines += ["", "Checks you may embed (the learner answers them; answers are not given):"]
    for item in inputs.candidates.values():
        fits = ", ".join(k for k, forms in ITEM_FORMS.items() if item.form in forms)
        lines.append(f"--- item_id={item.id} form={item.form} (use as: {fits})")
        lines.append(item.stem)
        lines += [f"({s.label}) {s.stem}" for s in item.subparts]
        lines += [f"[{c.id}] {c.text}" for c in item.choices]
    if not inputs.candidates:
        lines.append("(none: use predict_reveal, explainer or step_trace only)")
    return "\n".join(lines)


def _visible_text(parsed: LessonOut) -> str:
    parts = [f"{s.heading}\n{s.markdown}" for s in parsed.sections]
    for c in parsed.components:
        parts += [c.title or "", c.prompt or "", c.reveal or ""]
        parts += [f"{s.title}\n{s.text}" for s in c.steps]
    return "\n".join(parts)


def _excerpt(digest: str, page: int, excerpts: list[Excerpt]) -> tuple[str, int] | None:
    """The supplied excerpt a source names. Models mistype the tail of a long digest, so a
    unique excerpt on the same page whose digest shares the first 12 characters counts; an
    unresolved source is left out."""
    same = [e for e in excerpts if e.page == page and e.material_digest[:12] == digest[:12]]
    exact = [e for e in same if e.material_digest == digest]
    found = exact or (same if len(same) == 1 and len(digest) >= 12 else [])
    return (found[0].material_digest, page) if found else None


def assemble(parsed: LessonOut, inputs: LessonInputs, strict: bool = False) -> dict:
    """Validate a model output and return {markdown, sources, item_ids} (ValueError if bad).
    `strict` (the first attempt) rejects a malformed explainer so the model can fix it."""
    if not 1 <= len(parsed.sections) <= 8 or len(parsed.components) > 8:
        raise ValueError("write 1 to 8 sections and at most 8 components")
    resolved = (_excerpt(s.material_digest, s.page, inputs.excerpts) for s in parsed.sources)
    sources = list(dict.fromkeys(s for s in resolved if s is not None))
    if not sources:
        raise ValueError("sources must be non-empty and name supplied excerpts only")
    for section in parsed.sections:
        if ":::" in section.markdown or _LINK.search(section.markdown) or "<" in section.heading:
            raise ValueError("section markdown may not contain fences, HTML or external links")
    # A malformed or repeated component is left out, not the whole lesson: components are
    # optional practice, while prose, sources and leaks below stay strict.
    named = {c.item_id for c in parsed.components if c.item_id}  # dropped ones still guard
    kept: list[tuple[ComponentOut, dict]] = []
    used: list[str] = []
    last = len(parsed.sections) - 1
    for component in parsed.components:
        # One past the end is the one-based "after the last section"; keep it at the end.
        if not 0 <= component.after_section <= last + 1:
            continue
        try:
            payload = component_payload(component, inputs.candidates)
        except ValueError as error:
            if strict and component.type == "explainer":
                raise ValueError(
                    f"explainer {component.title!r}: {error}. Fix it or leave it out."
                ) from error
            continue
        item_id = payload["data"].get("item_id")
        if item_id in used:
            continue
        if item_id:
            used.append(item_id)
        kept.append((component, payload))
    dropped = len(parsed.components) - len(kept)
    if dropped:
        log.info("lesson %s: left out %d malformed component(s)", inputs.concept.id, dropped)
    parsed = parsed.model_copy(update={"components": [c for c, _ in kept]})
    shown = [_visible_text(parsed)]
    for _, payload in kept:
        if "explainer" in payload["data"]:
            shown += explainer_text(payload["data"]["explainer"])
    text = " ".join(" ".join(shown).split())
    for item in inputs.guarded:
        if item.id in named and leaks(text, item):
            raise ValueError(f"the lesson reveals the answer to check {item.id}")
        if any(line in text for line in private_lines(item)):
            raise ValueError("the lesson copies a reference solution of this topic")
    blocks: dict[int, list[str]] = {}
    ids: set[str] = set()
    for component, payload in kept:
        after = min(component.after_section, last)
        base, n = payload["id"], 1
        while payload["id"] in ids:
            n += 1
            payload["id"] = f"{base}-{n}"
        ids.add(payload["id"])
        blocks.setdefault(after, []).append(fence(payload))
    chunks = [f"# {inputs.concept.title}"]
    for index, section in enumerate(parsed.sections):
        chunks += [f"## {section.heading.strip()}", section.markdown.strip()]
        chunks += blocks.get(index, [])
    return {
        "markdown": "\n\n".join(chunks) + "\n",
        "sources": [{"material_digest": d, "page": p} for d, p in sources],
        "item_ids": used,
    }


def _prompt(inputs: LessonInputs) -> str:
    """Learner-specific, so after the shared course context (the cache boundary)."""
    parts = [inputs.learner]
    if inputs.request:
        parts.append(f"What the learner asked for in this version: {inputs.request}")
    if inputs.focus:
        ids = ", ".join(inputs.focus)
        parts.append(f"Prefer these checks; they test skills this learner failed: {ids}.")
    return "\n\n".join([*filter(None, parts), "Write the lesson."])


def lesson_call(inputs: LessonInputs) -> StudyCall:
    attempts: list[None] = []

    def check(output: dict) -> dict:
        attempts.append(None)  # a retry keeps a lesson whose explainer is still malformed
        return assemble(LessonOut.model_validate(output), inputs, strict=len(attempts) == 1)

    return StudyCall(
        stage="study.lesson",
        instructions=INSTRUCTIONS,
        context=_context(inputs),
        prompt=_prompt(inputs),
        schema=provider_json_schema(LessonOut),
        validate=check,
        max_tokens=16_000,
        tier="authoring",
    )
