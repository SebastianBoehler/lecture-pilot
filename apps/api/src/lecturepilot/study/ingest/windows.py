"""Bounded page windows that together cover every page of a file exactly once."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from lecturepilot.study.ingest.model_client import PageImage
from lecturepilot.study.ingest.page_store import read_page_image, read_page_text
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import PageManifest

MAX_WINDOW_CHARS = 40_000


@dataclass(frozen=True)
class Window:
    start: int  # first owned page (1-based)
    end: int  # last owned page
    before: int  # read-only context pages before start
    after: int  # read-only context pages after end

    @property
    def owned(self) -> range:
        return range(self.start, self.end + 1)

    @property
    def shown(self) -> range:
        return range(self.start - self.before, self.end + self.after + 1)


def page_windows(
    page_sizes: list[int], max_pages: int, *, before: int = 1, after: int = 2
) -> list[Window]:
    """Consecutive windows of at most `max_pages` pages and about MAX_WINDOW_CHARS characters.

    A single oversized page still forms its own window: pages are never cut or skipped."""
    count = len(page_sizes)
    windows: list[Window] = []
    start = 1
    while start <= count:
        end, size = start, page_sizes[start - 1]
        while (
            end < count
            and end - start + 1 < max_pages
            and size + page_sizes[end] <= MAX_WINDOW_CHARS
        ):
            size += page_sizes[end]
            end += 1
        windows.append(Window(start, end, min(before, start - 1), min(after, count - end)))
        start = end + 1
    return windows


def window_bounds(window: Window) -> list[int]:
    return [window.start, window.end, window.before, window.after]


def page_sizes(paths: KnowledgePaths, manifest: PageManifest) -> list[int]:
    return [
        len(read_page_text(paths, manifest.digest, page))
        for page in range(1, manifest.pages_extracted + 1)
    ]


def window_text(paths: KnowledgePaths, manifest: PageManifest, window: Window) -> str:
    parts = []
    for page in window.shown:
        role = "" if page in window.owned else " (context only, owned by another window)"
        text = read_page_text(paths, manifest.digest, page)
        parts.append(f"=== page {page}{role} ===\n{text}")
    return "\n\n".join(parts)


def window_images(
    paths: KnowledgePaths, manifest: PageManifest, window: Window, *, only_sparse: bool = False
) -> tuple[PageImage, ...]:
    if not manifest.images:
        return ()
    images = []
    for page in window.shown:
        if only_sparse and len(read_page_text(paths, manifest.digest, page).strip()) >= 80:
            continue
        png = read_page_image(paths, manifest.digest, page)
        if png:
            images.append(PageImage(f"Rendered page {page} of {manifest.path}:", png))
    return tuple(images)


async def file_windows(paths: KnowledgePaths, manifest: PageManifest, max_pages: int):
    return await asyncio.to_thread(lambda: page_windows(page_sizes(paths, manifest), max_pages))


async def window_payload(
    paths: KnowledgePaths, manifest: PageManifest, window: Window, *, only_sparse: bool = False
) -> tuple[str, tuple[PageImage, ...]]:
    """Page text and images of one window, read off the event loop."""

    def build():
        return (
            window_text(paths, manifest, window),
            window_images(paths, manifest, window, only_sparse=only_sparse),
        )

    return await asyncio.to_thread(build)


def check_page_coverage(pages, window: Window) -> None:
    """Every owned page exactly once, each with labels or a no-item reason."""
    seen = [p.page for p in pages]
    if sorted(seen) != list(window.owned):
        raise ValueError(f"pages must list each of pages {window.start}-{window.end} exactly once")
    for entry in pages:
        if not entry.labels and not (entry.no_item_reason or "").strip():
            raise ValueError(f"page {entry.page} needs labels or a no_item_reason")
