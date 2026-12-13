"""One tool registry for the text and the voice tutor (sync; runs in worker threads).

Page tools (`search_pages`, `read_page`) read only open course pages; `remember_learner` saves
one sentence about the learner as a course note (lessons and the tutor read it). Canvas tools (`focus`,
`highlight`, `open_page`, `show_plot`, `open_lesson`) are validated here and become typed
canvas commands; nothing the model writes reaches the web unvalidated. Outputs go only to
the model, never to the browser. Every call is logged by name and outcome, without text.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field
from typing import Any

from fastapi import HTTPException

from lecturepilot.study_api.canvas_lesson import QUOTE_MAX, QUOTE_MIN, count_quote, read_lesson
from lecturepilot.study_api.learner_brief import remember
from lecturepilot.study_api.page_access import open_materials, page_view, read_visible
from lecturepilot.study_api.page_access import search_pages
from lecturepilot.study_api.plot_expression import PlotExpressionError, parameters_used
from lecturepilot.study_api.plot_expression import parse_plot_expression
from lecturepilot.study_api.store import StudyStore
from lecturepilot.study_api.tutor_specs import CANVAS_TOOLS, PAGE_TOOLS, SPECS

log = logging.getLogger(__name__)
PAGE_CHARS = 6_000


class ToolRefused(ValueError):
    """A tool call the server will not execute; the message goes back to the model."""


@dataclass
class TutorToolbox:
    store: StudyStore
    course_id: str
    canvas: Any = None  # TextCanvas | VoiceCanvas; None: page tools only
    lesson_concept: str | None = None  # the lesson on screen, if any
    navigation: bool = True  # False during an unanswered attempt: stay on the problem
    citations: list[dict] = field(default_factory=list)
    activity: list[dict] = field(default_factory=list)

    def specs(self) -> list[dict]:
        names = PAGE_TOOLS + (CANVAS_TOOLS if self.canvas else ())
        return [SPECS[name] for name in names]

    def run(self, name: str, arguments: dict) -> str:
        """Execute one call; the result (JSON or page text) is for the model only."""
        if name not in {spec["name"] for spec in self.specs()}:
            return json.dumps({"error": f"Unknown tool {name}."})
        try:
            result = getattr(self, f"_{name}")(**(arguments or {}))
        except (ToolRefused, TypeError, ValueError) as error:
            log.info("tutor tool %s refused", name)
            self.activity.append({"tool": name, "ok": False})
            return json.dumps({"error": str(error)[:300]})
        log.info("tutor tool %s ok", name)
        self.activity.append({"tool": name, "ok": True})
        return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)

    # Text-tutor compatibility: fakes and the native seam call these directly.
    def read_page(self, material_digest: str, page: int) -> str:
        return self.run("read_page", {"material_digest": material_digest, "page": page})

    def search(self, query: str) -> list[dict]:
        out = json.loads(self.run("search_pages", {"query": query}))
        return out if isinstance(out, list) else []

    def _search_pages(self, query: str) -> list[dict]:
        try:
            return [h.model_dump() for h in search_pages(self.store, self.course_id, query).hits]
        except HTTPException:
            return []

    def _read_page(self, material_digest: str, page: int) -> str:
        try:
            text = read_visible(self.store, self.course_id, str(material_digest), int(page))
        except HTTPException:
            return "This page is not available."
        key = (material_digest, int(page))
        if all((c["material_digest"], c["page"]) != key for c in self.citations):
            paths = {m.digest: m.path for m in open_materials(self.store, self.course_id)}
            self.citations.append(
                {
                    "material_digest": material_digest,
                    "page": int(page),
                    "path": paths.get(material_digest),
                    "excerpt": " ".join(text.split())[:200],
                }
            )
        return text[:PAGE_CHARS]

    def _remember_learner(self, note: str) -> dict:
        remember(self.store, self.course_id, note, "tutor")
        return {"saved": True, "note": "Later lessons and tutoring will take this into account."}

    def _lesson(self):
        if self.lesson_concept is None:
            raise ToolRefused("No lesson is on screen. Use open_lesson first.")
        lesson = read_lesson(self.store, self.course_id, self.lesson_concept)
        if lesson is None:
            raise ToolRefused("The lesson on screen is not ready yet.")
        return lesson

    def _show(self, kind: str, payload: dict) -> dict:
        command = self.canvas.push(kind, payload)
        return {"command_id": command["id"], **self.canvas.confirm(command)}

    def _focus(self, target: str) -> dict:
        lesson = self._lesson()
        found = lesson.target(str(target))
        if found is None:
            raise ToolRefused(f"No target {target!r}. Targets: {[t.id for t in lesson.targets]}")
        payload = {"concept_id": lesson.concept_id, "revision": lesson.revision,
                   "target": found.id, "title": found.title}  # fmt: skip
        return self._show("focus", payload)

    def _highlight(self, block_id: str, quote: str, occurrence: int = 1) -> dict:
        lesson = self._lesson()
        found = lesson.target(str(block_id))
        if found is None:
            raise ToolRefused(f"No block {block_id!r} in the lesson on screen.")
        quote = " ".join(str(quote).split())
        if not QUOTE_MIN <= len(quote) <= QUOTE_MAX:
            raise ToolRefused(f"Quote {QUOTE_MIN} to {QUOTE_MAX} characters of the block text.")
        occurrence = int(occurrence or 1)
        if not 1 <= occurrence <= count_quote(found, quote):
            raise ToolRefused(
                "That exact quote is not in this block as plain text; copy a phrase of words "
                "from its text that contains no formula and does not run across one."
            )
        payload = {"concept_id": lesson.concept_id, "revision": lesson.revision,
                   "block_id": found.id, "title": found.title, "quote": quote,
                   "occurrence": occurrence}  # fmt: skip
        return self._show("highlight", payload)

    def _open_page(self, material_digest: str, page: int) -> dict:
        try:
            view = page_view(self.store, self.course_id, str(material_digest), int(page))
        except HTTPException as error:
            raise ToolRefused("This page is not available.") from error
        payload = {"material_digest": view.material_digest, "page": view.page,
                   "path": view.path, "page_count": view.page_count,
                   "has_image": view.image_url is not None}  # fmt: skip
        return self._show("open_page", payload)

    def _show_plot(
        self,
        expression: str,
        x_min: float = -5,
        x_max: float = 5,
        parameters: dict | None = None,
        title: str | None = None,
        x_label: str | None = None,
        y_label: str | None = None,
    ) -> dict:
        try:
            tree = parse_plot_expression(str(expression))
        except PlotExpressionError as error:
            raise ToolRefused(f"Invalid expression: {error}") from error
        x_min, x_max = float(x_min), float(x_max)
        if not (math.isfinite(x_min) and math.isfinite(x_max) and x_min < x_max):
            raise ToolRefused("x_min must be below x_max.")
        if x_max - x_min > 1_000 or max(abs(x_min), abs(x_max)) > 10_000:
            raise ToolRefused("Keep the x range within ±10000 and at most 1000 wide.")
        given = parameters or {}
        values = {}
        for name in parameters_used(tree):
            value = given.get(name)
            if not isinstance(value, int | float) or not math.isfinite(value):
                raise ToolRefused(f"Give a finite value for parameter {name}.")
            values[name] = float(value)
        payload = {"expression": str(expression).strip(), "tree": tree, "parameters": values,
                   "x_min": x_min, "x_max": x_max, "title": _label(title),
                   "x_label": _label(x_label), "y_label": _label(y_label)}  # fmt: skip
        return self._show("show_plot", payload)

    def _open_lesson(self, concept_id: str) -> dict:
        if not self.navigation:
            raise ToolRefused("The learner is working on a problem; do not navigate away.")
        concept = self.store.require_snapshot(self.course_id).concept(str(concept_id))
        if concept is None:
            raise ToolRefused("Unknown concept id.")
        from lecturepilot.study_api.voice_gate import has_unanswered

        if has_unanswered(self.store, self.course_id, concept.id):
            raise ToolRefused("The learner has an unanswered problem on that topic.")
        lesson = read_lesson(self.store, self.course_id, concept.id)
        if lesson is None:
            raise ToolRefused("That lesson has not been written yet; stay on this one.")
        self.lesson_concept = concept.id
        payload = {"concept_id": concept.id, "revision": lesson.revision, "title": lesson.title}
        return {**self._show("open_lesson", payload), "outline": lesson.outline()}


def _label(value: str | None) -> str | None:
    text = " ".join(str(value).split())[:80] if value else ""
    return text or None
