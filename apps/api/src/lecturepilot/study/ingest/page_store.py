"""Read and write extracted pages. Callers decide visibility; see `visibility.py`."""

from __future__ import annotations

import os

from pydantic import ValidationError

from lecturepilot.core.durable_files import ensure_durable_directory
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import PageManifest


def read_manifest(paths: KnowledgePaths, digest: str) -> PageManifest | None:
    path = paths.page_manifest(digest)
    if not path.is_file() or path.is_symlink():
        return None
    try:
        return PageManifest.model_validate_json(path.read_bytes())
    except (OSError, ValidationError):
        return None


def read_page_text(paths: KnowledgePaths, digest: str, page: int) -> str:
    return paths.page_text(digest, page).read_text(encoding="utf-8")


def read_page_image(paths: KnowledgePaths, digest: str, page: int) -> bytes | None:
    path = paths.page_image(digest, page)
    return path.read_bytes() if path.is_file() and not path.is_symlink() else None


def page_texts(paths: KnowledgePaths, manifest: PageManifest) -> dict[int, str]:
    return {
        page: read_page_text(paths, manifest.digest, page)
        for page in range(1, manifest.pages_extracted + 1)
    }


def write_page_image(paths: KnowledgePaths, digest: str, page: int, png: bytes) -> None:
    target = paths.page_image(digest, page)
    ensure_durable_directory(target.parent)
    temporary = target.with_name(f".{target.name}.tmp")
    with open(temporary, "wb") as handle:
        handle.write(png)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(temporary, 0o600)
    temporary.replace(target)
