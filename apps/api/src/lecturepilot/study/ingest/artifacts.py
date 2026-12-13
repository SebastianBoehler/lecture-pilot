"""Content-addressed resume points for ingestion steps.

An artifact key hashes the step, its prompt version and every input that shaped the call.
Re-running a job after a crash, or after adding files, reuses every artifact whose inputs are
unchanged and only performs the missing calls.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from lecturepilot.core.durable_files import atomic_write_json
from lecturepilot.study.ingest.paths import KnowledgePaths


def artifact_key(step: str, version: str, *parts: Any) -> str:
    digest = hashlib.sha256()
    digest.update(f"{step}\0{version}\0".encode())
    for part in parts:
        digest.update(json.dumps(part, sort_keys=True, ensure_ascii=False).encode())
        digest.update(b"\0")
    return digest.hexdigest()[:40]


def text_digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class ArtifactStore:
    def __init__(self, paths: KnowledgePaths) -> None:
        self.paths = paths

    def get(self, step: str, key: str) -> dict | None:
        path = self.paths.artifact(step, key)
        if not path.is_file() or path.is_symlink():
            return None
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None  # a torn or foreign file is redone, never trusted
        return value if isinstance(value, dict) and value.get("key") == key else None

    def put(self, step: str, key: str, value: dict) -> dict:
        record = {**value, "key": key}
        atomic_write_json(self.paths.artifact(step, key), record)
        return record


LANGUAGE_NAMES = {"de": "German", "en": "English"}


def language_line(code: str) -> str:
    """The course language rule for calls that write titles, summaries or items."""
    name = LANGUAGE_NAMES.get(code, code)
    return (
        f"Course language: {name}. Write every title, summary and generated text in {name}, "
        "whatever the source's language; add an established term from the source in parentheses "
        "once when it differs."
    )
