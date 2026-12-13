"""Defence in depth: refuse any model request that carries sealed page text or images.

Built after the sealing decision from the sealed files' extracted pages. Lines that also occur
anywhere in unsealed material (shared headers, boilerplate, a title inside a longer line) are
ignored so they do not block legitimate calls. The check is by substring, so the exclusion is
by substring too.
"""

from __future__ import annotations

import hashlib

from lecturepilot.study.ingest.calls import SealedLeak
from lecturepilot.study.ingest.model_client import ModelRequest
from lecturepilot.study.ingest.page_store import page_texts, read_page_image
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import PageManifest

MIN_LINE = 24


class SealGuard:
    def __init__(
        self, paths: KnowledgePaths, sealed: list[PageManifest], open_: list[PageManifest]
    ) -> None:
        public = corpus(paths, open_)
        self.lines: set[str] = set()
        self.images: set[str] = set()
        for manifest in sealed:
            for page, text in page_texts(paths, manifest).items():
                self.lines |= distinct_lines(text, public)
                png = read_page_image(paths, manifest.digest, page)
                if png:
                    self.images.add(hashlib.sha256(png).hexdigest())

    def __call__(self, request: ModelRequest) -> None:
        texts = request.texts()
        for line in self.lines:
            if any(line in text for text in texts):
                raise SealedLeak(f"{request.step} request carried sealed material; not sent.")
        for image in request.images:
            if hashlib.sha256(image.png).hexdigest() in self.images:
                raise SealedLeak(f"{request.step} request carried a sealed page; not sent.")


def corpus(paths: KnowledgePaths, manifests: list[PageManifest]) -> str:
    """All page text of `manifests`, one string, for substring exclusion."""
    return "\n".join(text for m in manifests for text in page_texts(paths, m).values())


def distinct_lines(text: str, other: str) -> set[str]:
    """Long lines of `text` that occur nowhere in `other` (not even inside a longer line)."""
    return {line for line in _lines(text) if line not in other}


def _lines(text: str) -> set[str]:
    return {stripped for line in text.splitlines() if len(stripped := line.strip()) >= MIN_LINE}
