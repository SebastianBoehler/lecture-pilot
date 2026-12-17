"""In-app page access and search over open course pages (citations, lessons, tutor tools).

Everything goes through `visible_page_text`, which refuses sealed files and reference
solutions; search only considers materials that are open, not solutions and ready.
"""

from __future__ import annotations

import re

from fastapi import HTTPException

from lecturepilot.study.ingest.page_store import read_page_image
from lecturepilot.study.ingest.visibility import PRIVATE_ROLES, HiddenMaterial, visible_page_text
from lecturepilot.study.knowledge import Material
from lecturepilot.study_api.item_wire import Wire
from lecturepilot.study_api.store import StudyStore

_WORD = re.compile(r"\w{2,}", re.UNICODE)
EXCERPT = 240


class PageView(Wire):
    material_digest: str
    page: int
    path: str
    page_count: int
    text: str
    image_url: str | None = None


class SearchHit(Wire):
    material_digest: str
    page: int
    path: str
    excerpt: str


class SearchView(Wire):
    query: str
    hits: list[SearchHit]


def open_materials(store: StudyStore, course_id: str) -> list[Material]:
    return [
        m
        for m in store.materials(course_id).materials
        if not m.sealed and m.role not in PRIVATE_ROLES and m.status == "ready"
    ]


def _material(store: StudyStore, course_id: str, digest: str) -> Material:
    found = next((m for m in open_materials(store, course_id) if m.digest == digest), None)
    if found is None:
        raise HTTPException(404, "Page not found.")
    return found


def read_visible(store: StudyStore, course_id: str, digest: str, page: int) -> str:
    try:
        return visible_page_text(
            store.knowledge_paths(course_id), store.materials(course_id), digest, page
        )
    except (HiddenMaterial, OSError, ValueError) as error:
        raise HTTPException(404, "Page not found.") from error


def page_view(store: StudyStore, course_id: str, digest: str, page: int) -> PageView:
    material = _material(store, course_id, digest)
    text = read_visible(store, course_id, digest, page)
    has_image = store.knowledge_paths(course_id).page_image(digest, page).is_file()
    base = f"/courses/{course_id}/knowledge/pages/{digest}/{page}"
    return PageView(
        material_digest=digest,
        page=page,
        path=material.path,
        page_count=material.pages_extracted,
        text=text,
        image_url=f"{base}/image" if has_image else None,
    )


def page_image(store: StudyStore, course_id: str, digest: str, page: int) -> bytes:
    _material(store, course_id, digest)
    read_visible(store, course_id, digest, page)  # same visibility rule as the text
    data = read_page_image(store.knowledge_paths(course_id), digest, page)
    if data is None:
        raise HTTPException(404, "This page has no rendered image.")
    return data


def _excerpt(text: str, terms: list[str]) -> str:
    lowered = text.casefold()
    first = min((i for t in terms if (i := lowered.find(t)) >= 0), default=0)
    start = max(0, first - EXCERPT // 3)
    snippet = " ".join(text[start : start + EXCERPT].split())
    return ("…" if start else "") + snippet + ("…" if start + EXCERPT < len(text) else "")


def search_pages(store: StudyStore, course_id: str, query: str, limit: int = 8) -> SearchView:
    terms = list(dict.fromkeys(w.casefold() for w in _WORD.findall(query)))
    if not terms:
        raise HTTPException(422, "Search for at least one word.")
    scored: list[tuple[float, SearchHit]] = []
    materials = store.materials(course_id)
    paths = store.knowledge_paths(course_id)
    for material in materials.materials:
        if material.sealed or material.role in PRIVATE_ROLES or material.status != "ready":
            continue
        for page in range(1, material.pages_extracted + 1):
            try:
                text = visible_page_text(paths, materials, material.digest, page)
            except (HiddenMaterial, OSError, ValueError):
                continue
            lowered = text.casefold()
            found = [t for t in terms if t in lowered]
            if not found:
                continue
            score = len(found) * 10 + sum(lowered.count(t) for t in found)
            score += 25 if query.casefold().strip() in lowered else 0
            hit = SearchHit(
                material_digest=material.digest,
                page=page,
                path=material.path,
                excerpt=_excerpt(text, found),
            )
            scored.append((score, hit))
    scored.sort(key=lambda s: (-s[0], s[1].path, s[1].page))
    return SearchView(query=query, hits=[hit for _, hit in scored[:limit]])
