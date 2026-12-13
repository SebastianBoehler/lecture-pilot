"""Paths of the knowledge image under `courses/<course-id>/knowledge/`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from lecturepilot.core.storage_layout import StorageLayout

_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_STEP = re.compile(r"^[a-z][a-z0-9_-]{0,40}$")
_KEY = re.compile(r"^[0-9a-f]{16,64}$")
_ITEM = re.compile(r"^[a-z][a-z0-9-]{2,80}$")


def require_digest(digest: str) -> str:
    if not _DIGEST.fullmatch(digest):
        raise ValueError("material digest must be a lowercase SHA-256 hex string")
    return digest


def require_item_id(item_id: str) -> str:
    if not _ITEM.fullmatch(item_id):
        raise ValueError(f"invalid item id: {item_id!r}")
    return item_id


@dataclass(frozen=True)
class KnowledgePaths:
    layout: StorageLayout
    course_id: str

    @property
    def root(self) -> Path:
        return self.layout.course_root(self.course_id) / "knowledge"

    @property
    def uploads(self) -> Path:
        return self.layout.course_uploads_dir(self.course_id)

    @property
    def compiled(self) -> Path:
        return self.layout.course_normalized_dir(self.course_id) / "ingest"

    @property
    def materials(self) -> Path:
        return self.root / "materials.json"

    @property
    def concepts(self) -> Path:
        return self.root / "concepts.json"

    @property
    def revision(self) -> Path:
        return self.root / "revision.json"

    @property
    def items_dir(self) -> Path:
        return self.root / "items"

    def item(self, item_id: str) -> Path:
        return self.items_dir / f"{require_item_id(item_id)}.json"

    def item_history(self, item_id: str, revision: int) -> Path:
        return self.items_dir / "history" / f"{require_item_id(item_id)}@{int(revision)}.json"

    def pages(self, digest: str) -> Path:
        return self.root / "pages" / require_digest(digest)

    def page_text(self, digest: str, page: int) -> Path:
        return self.pages(digest) / f"{_page(page)}.txt"

    def page_image(self, digest: str, page: int) -> Path:
        return self.pages(digest) / f"{_page(page)}.png"

    def page_manifest(self, digest: str) -> Path:
        return self.pages(digest) / "manifest.json"

    @property
    def ingest_dir(self) -> Path:
        return self.root / "ingest"

    @property
    def status(self) -> Path:
        return self.ingest_dir / "status.json"

    @property
    def overrides(self) -> Path:
        return self.root / "overrides.json"

    @property
    def report(self) -> Path:
        return self.ingest_dir / "report.json"

    def artifact(self, step: str, key: str) -> Path:
        if not _STEP.fullmatch(step) or not _KEY.fullmatch(key):
            raise ValueError("invalid artifact step or key")
        return self.ingest_dir / "artifacts" / step / f"{key}.json"


def _page(page: int) -> str:
    if not isinstance(page, int) or page < 1:
        raise ValueError("page numbers start at 1")
    return f"{page:05d}"
