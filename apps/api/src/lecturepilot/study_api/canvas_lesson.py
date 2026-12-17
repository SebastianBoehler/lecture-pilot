"""Addressable targets of a stored lesson for the tutor's canvas tools (sync; worker threads).

A lesson page is `# Title`, then `## Heading` sections with Markdown, and component fences.
Targets are `section-<n>` (1-based, in heading order; the web counts the same `h2`s) and the
component ids already in the fences. Only text the learner can see is addressable: section
prose, component titles, prompts and visible steps (never a hidden `reveal`).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from lecturepilot.study_api.lesson_jobs import is_current, read_status
from lecturepilot.study_api.safe_files import LinkedPath, read_bytes
from lecturepilot.study_api.store import StudyStore

_FENCE = re.compile(r"^:::component[ \t]*\r?\n([\s\S]*?)^:::[ \t]*\r?$", re.MULTILINE)
_HEADING = re.compile(r"^## +(.+)$", re.MULTILINE)
_MARKUP = re.compile(r"[*_`#>$\\]|\[|\]\([^)]*\)")
# Rendered math is not text on screen (the web skips KaTeX when it looks for a quote), so a
# quote may neither contain math nor run across a formula.
_MATH = re.compile(r"\$\$.*?\$\$|\\\[.*?\\\]|\\\(.*?\\\)|\$[^$\n]+?\$", re.DOTALL)
_GAP = "\u2063"  # where a formula was: no quote matches across it
_TYPOGRAPHY = str.maketrans({"“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "–": "-", "—": "-"})
QUOTE_MIN, QUOTE_MAX = 3, 200
OUTLINE_CHARS, TARGET_CHARS = 12_000, 2_500


@dataclass(frozen=True)
class LessonTarget:
    id: str
    kind: str  # "section" or the component type
    title: str
    text: str  # visible text, Markdown
    item_id: str | None = None


@dataclass(frozen=True)
class OpenLesson:
    concept_id: str
    revision: str  # generated_at: commands carry it so the web rejects stale targets
    title: str
    targets: list[LessonTarget]

    def target(self, target_id: str) -> LessonTarget | None:
        return next((t for t in self.targets if t.id == target_id), None)

    def outline(self) -> str:
        """Targets with their visible text, so highlight quotes can be exact."""
        lines = [f"Lesson on screen: {self.title} (concept {self.concept_id}). Targets:"]
        budget = OUTLINE_CHARS
        for t in self.targets:
            text = " ".join(t.text.split())[: min(TARGET_CHARS, max(budget, 0))]
            budget -= len(text)
            lines.append(f"[{t.id}] ({t.kind}) {t.title}" + (f"\n{text}" if text else ""))
        return "\n".join(lines)


def plain(text: str) -> str:
    """Comparable form: Markdown and TeX markers removed, whitespace collapsed, casefolded."""
    return " ".join(_MARKUP.sub(" ", text.translate(_TYPOGRAPHY)).split()).casefold()


def count_quote(target: LessonTarget, quote: str) -> int:
    needle = plain(quote)
    if not needle or _MATH.search(quote) or "\\" in quote:
        return 0
    haystack, count, start = plain(_MATH.sub(f" {_GAP} ", target.text)), 0, 0
    while (index := haystack.find(needle, start)) >= 0:
        count, start = count + 1, index + 1
    return count


def _component(raw: str) -> LessonTarget | None:
    try:
        block = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(block, dict) or not isinstance(block.get("id"), str):
        return None
    data = block.get("data") if isinstance(block.get("data"), dict) else {}
    parts = [block.get("title") or "", block.get("prompt") or ""]
    for step in data.get("steps") or []:
        if isinstance(step, dict):
            parts += [str(step.get("title") or ""), str(step.get("text") or "")]
    if block.get("type") == "function_plot":
        parts.append(str(data.get("expression") or ""))
    title = block.get("title") or block.get("prompt") or block.get("type") or "component"
    text = "\n".join(p for p in parts if p)
    return LessonTarget(
        block["id"], str(block.get("type")), str(title)[:80], text, data.get("item_id")
    )


def parse_lesson(concept_id: str, revision: str, markdown: str) -> OpenLesson:
    title_match = re.search(r"^# +(.+)$", markdown, re.MULTILINE)
    targets: list[LessonTarget] = []
    sections: list[list] = []  # [heading, text parts]
    chunks = _FENCE.split(markdown)
    for index, chunk in enumerate(chunks):
        if index % 2:
            if (component := _component(chunk)) is not None:
                targets.append(component)
            continue
        pieces = _HEADING.split(chunk)
        if sections:
            sections[-1][1].append(pieces[0])
        for at in range(1, len(pieces), 2):
            sections.append([pieces[at].strip(), [pieces[at + 1]]])
            targets.append(LessonTarget(f"section-{len(sections)}", "section", "", ""))
    numbered = {f"section-{n}": s for n, s in enumerate(sections, 1)}
    resolved = [
        LessonTarget(t.id, t.kind, numbered[t.id][0], "\n".join(numbered[t.id][1]))
        if t.kind == "section"
        else t
        for t in targets
    ]
    title = title_match.group(1).strip() if title_match else concept_id
    return OpenLesson(concept_id, revision, title, resolved)


def read_lesson(store: StudyStore, course_id: str, concept_id: str) -> OpenLesson | None:
    """The stored, current lesson, or None. Never starts generation."""
    meta = read_status(store, course_id, concept_id)
    if meta is None or meta.get("status") != "ready" or not is_current(store, course_id, meta):
        return None
    paths = store.paths(course_id)
    try:
        data = read_bytes(paths.lesson(concept_id), paths.course_root)
    except LinkedPath:
        return None
    if data is None:
        return None
    return parse_lesson(concept_id, str(meta.get("generated_at")), data.decode("utf-8"))
