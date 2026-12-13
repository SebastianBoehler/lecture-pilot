"""Isolated extraction of sealed past papers (tasks, solutions, criteria, concept tags).

A sealed paper is reserved for the final sealed mock, but its items must exist for that mock.
Its calls run through `SealedRunner`: separate step names (`sealed-tasks`, ...) in the status
and usage log, separate artifacts, and an `IsolationGuard` that refuses any request whose
prompt carries a line or page image of open material. So a sealed paper is only ever sent to
a model on its own, and nothing derived from open material is mixed into its calls beyond the
concept list used for tagging. The items it yields are stored with status `sealed`; they stay
out of lessons, generated items, the tutor and search until the sealed mock.
"""

from __future__ import annotations

import hashlib
from dataclasses import replace

from lecturepilot.study.ingest.calls import SealedLeak, StepRunner
from lecturepilot.study.ingest.model_client import ModelRequest
from lecturepilot.study.ingest.page_store import page_texts, read_page_image
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import PageManifest
from lecturepilot.study.ingest.seal_guard import corpus, distinct_lines

PREFIX = "sealed-"


class SealedRunner(StepRunner):
    """A StepRunner whose calls are metered and stored under `sealed-<step>`. Artifacts saved
    before the paper was sealed (when it was still open material) are reused, not re-sent."""

    def step(self, name: str):
        return super().step(name if name.startswith(PREFIX) else PREFIX + name)

    async def cached(self, step: str, key: str, valid=None) -> dict | None:
        """`step` is the logical name; a sealed artifact wins over one saved while open."""
        logical = step.removeprefix(PREFIX)
        found = await super().cached(PREFIX + logical, key, valid)
        if found is None:
            found = await super().cached(logical, key, valid)
        return found

    async def call(
        self, request: ModelRequest, key: str, *, extra: dict | None = None, recheck: bool = False
    ) -> dict:
        sealed = replace(request, step=PREFIX + request.step.removeprefix(PREFIX))
        return await super().call(sealed, key, extra=extra, recheck=recheck)

    async def put(self, step: str, key: str, value: dict) -> dict:
        return await super().put(PREFIX + step, key, value)


class IsolationGuard:
    """Refuse a sealed-paper request whose prompt or images carry open material."""

    def __init__(
        self, paths: KnowledgePaths, sealed: list[PageManifest], open_: list[PageManifest]
    ) -> None:
        sealed_text = corpus(paths, sealed)
        self.lines: set[str] = set()
        self.images: set[str] = set()
        for manifest in open_:
            for page, text in page_texts(paths, manifest).items():
                self.lines |= distinct_lines(text, sealed_text)
                png = read_page_image(paths, manifest.digest, page)
                if png:
                    self.images.add(hashlib.sha256(png).hexdigest())

    def __call__(self, request: ModelRequest) -> None:
        texts = (request.prompt, *(image.label for image in request.images))
        for line in self.lines:
            if any(line in text for text in texts):
                raise SealedLeak(f"{request.step} would mix open material into a sealed call.")
        for image in request.images:
            if hashlib.sha256(image.png).hexdigest() in self.images:
                raise SealedLeak(f"{request.step} would mix an open page into a sealed call.")
