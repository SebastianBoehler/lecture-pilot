"""The course's own teaching pages for an item, so the grader judges an answer against the
definitions and notation the learner was taught, not a textbook's.

Two retrievals, merged: the pages anchoring the item's topics (where each concept is
taught), and the pages that best match the task's own wording and rubric (BM25 over every
open teaching page), so a mis-tagged item still finds its page. Open teaching materials
only (script, slides, notes, formula sheet): never an exercise sheet, a past exam, a
solution or anything sealed. Stable per item, so it goes before the prompt-cache boundary.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from fastapi import HTTPException

from lecturepilot.study.items import Item
from lecturepilot.study_api.lessons import PAGE_CHARS
from lecturepilot.study_api.page_access import open_materials, read_visible
from lecturepilot.study_api.store import StudyStore

TEACHING_ROLES = frozenset({"script", "slides", "notes", "formula_sheet"})
MAX_CONCEPTS = 3
MATCHED_PAGES = 2
MAX_PAGES = 4
LIMIT = 14_000
_TERM = re.compile(r"\w{3,}")


def terms(text: str) -> list[str]:
    return _TERM.findall(text.casefold())


def bm25(pages: dict, query: list[str], k1: float = 1.2, b: float = 0.75) -> list:
    """Page keys by Okapi BM25 score for `query`, best first; pages without a query term
    are left out."""
    counts = {key: Counter(terms(text)) for key, text in pages.items()}
    if not counts:
        return []
    average = sum(sum(c.values()) for c in counts.values()) / len(counts) or 1.0
    frequency = Counter(term for c in counts.values() for term in c)
    wanted = set(query)
    scored = []
    for key, count in counts.items():
        length = sum(count.values())
        score = 0.0
        for term in wanted & count.keys():
            idf = math.log(1 + (len(counts) - frequency[term] + 0.5) / (frequency[term] + 0.5))
            tf = count[term]
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length / average))
        if score > 0:
            scored.append((-score, key))
    return [key for _, key in sorted(scored)]


def teaching_context(store: StudyStore, course_id: str, item: Item) -> str:
    snapshot = store.require_snapshot(course_id)
    materials = {m.digest: m for m in open_materials(store, course_id) if m.role in TEACHING_ROLES}

    def text(digest: str, page: int) -> str:
        try:
            return read_visible(store, course_id, digest, page)
        except HTTPException:
            return ""

    spots: list[tuple[str, int]] = []
    for concept_id in item.concept_ids[:MAX_CONCEPTS]:
        concept = snapshot.concept(concept_id)
        anchor = next(
            (a for a in (concept.anchors if concept else []) if a.material_digest in materials),
            None,
        )
        if anchor is not None:
            spots.append((anchor.material_digest, anchor.page))
    pages = {
        (m.digest, page): text(m.digest, page)
        for m in materials.values()
        for page in range(1, m.pages_extracted + 1)
    }
    task = [item.stem, *(s.stem for s in item.subparts), *(c.text for c in item.private.criteria)]
    spots += bm25(pages, terms("\n".join(task)))[:MATCHED_PAGES]
    blocks = []
    for digest, page in list(dict.fromkeys(spots))[:MAX_PAGES]:
        body = (pages.get((digest, page)) or text(digest, page)).strip()
        if body:
            blocks.append(f"[{materials[digest].path} p.{page}]\n{body[:PAGE_CHARS]}")
    return "\n\n".join(blocks)[:LIMIT]
