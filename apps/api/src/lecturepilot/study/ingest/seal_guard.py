"""Defence in depth: refuse any model request that carries sealed page text or images.

Built after the sealing decision from the sealed files' extracted pages. Lines that also occur
in unsealed material (shared headers, boilerplate) are ignored so they do not block
legitimate calls.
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
        public_lines = {
            line
            for manifest in open_
            for text in page_texts(paths, manifest).values()
            for line in _lines(text)
        }
        self.lines: set[str] = set()
        self.images: set[str] = set()
        for manifest in sealed:
            for page, text in page_texts(paths, manifest).items():
                self.lines |= _lines(text) - public_lines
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


def _lines(text: str) -> set[str]:
    return {stripped for line in text.splitlines() if len(stripped := line.strip()) >= MIN_LINE}
