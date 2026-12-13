"""Split text-like uploads into pages without dropping a single line."""

from __future__ import annotations

import json

from lecturepilot.sources.source_normalization_models import NormalizedDocument

PAGE_LINES = 80
PAGE_CHARS = 6_000


def text_pages(text: str) -> list[str]:
    """Pages of at most PAGE_LINES lines / about PAGE_CHARS chars, preferring blank-line cuts."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    pages: list[str] = []
    current: list[str] = []
    size = 0
    for line in lines:
        current.append(line)
        size += len(line) + 1
        full = len(current) >= PAGE_LINES or size >= PAGE_CHARS
        soft = len(current) >= PAGE_LINES * 3 // 4 and not line.strip()
        if full or soft:
            pages.append("\n".join(current))
            current, size = [], 0
    if any(part.strip() for part in current) or not pages:
        pages.append("\n".join(current))
    return pages


def notebook_text(raw: str) -> str:
    """Markdown and code cells plus their textual outputs, in order."""
    notebook = json.loads(raw)
    if not isinstance(notebook, dict) or not isinstance(notebook.get("cells"), list):
        raise ValueError("The notebook has no cell list.")
    chunks: list[str] = []
    for number, cell in enumerate(notebook["cells"], start=1):
        if not isinstance(cell, dict):
            continue
        kind = str(cell.get("cell_type") or "cell")
        chunks.append(f"[cell {number}: {kind}]\n{_joined(cell.get('source'))}")
        for output in cell.get("outputs") or []:
            if not isinstance(output, dict):
                continue
            text = output.get("text") or (output.get("data") or {}).get("text/plain")
            if text:
                chunks.append(f"[cell {number}: output]\n{_joined(text)}")
    return "\n\n".join(chunks)


def normalized_pages(document: NormalizedDocument) -> list[str]:
    """One page per page/slide/sheet locator, in document order."""
    groups: dict[str, list[str]] = {}
    for block in document.blocks:
        locator = block.locator
        key = (
            f"page {locator.page}"
            if locator.page
            else f"slide {locator.slide}"
            if locator.slide
            else f"sheet {locator.sheet}"
            if locator.sheet
            else "document"
        )
        text = block.text or ""
        if block.cells:
            rows: dict[int, list[str]] = {}
            for cell in block.cells:
                rows.setdefault(cell.row, []).append("" if cell.value is None else str(cell.value))
            text = "\n".join("\t".join(values) for _, values in sorted(rows.items()))
        if text.strip():
            groups.setdefault(key, []).append(text)
    return ["\n\n".join(parts) for parts in groups.values()] or [""]


def _joined(value: object) -> str:
    if isinstance(value, list):
        return "".join(str(part) for part in value)
    return str(value or "")
