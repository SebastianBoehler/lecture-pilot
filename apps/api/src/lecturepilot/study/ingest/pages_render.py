"""PyMuPDF page extraction, run inside the bounded worker pool.

Every page is extracted: text in reading order (`sort=True`) and a PNG rendered at a bounded
resolution. Callers batch page ranges so one worker call stays inside its time budget.
"""

from __future__ import annotations

MAX_DPI = 110
MAX_SIDE_PX = 1800
PAGE_BATCH = 12


def document_page_count(path: str) -> int:
    import fitz

    with fitz.open(path) as document:
        return len(document)


def render_pages(path: str, start: int, end: int) -> list[tuple[str, bytes]]:
    """Pages [start, end) as (text, png). Images open as one-page documents."""
    import fitz

    pages: list[tuple[str, bytes]] = []
    with fitz.open(path) as document:
        for index in range(start, min(end, len(document))):
            page = document.load_page(index)
            text = page.get_text("text", sort=True)
            longest = max(float(page.rect.width), float(page.rect.height), 1.0)
            dpi = min(MAX_DPI, MAX_SIDE_PX * 72 / longest)
            scale = dpi / 72
            pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            pages.append((text, pixmap.tobytes("png")))
    return pages
