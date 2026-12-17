"""The per-course ingestion status file (no course text, no private item data)."""

from __future__ import annotations

import threading
from pathlib import Path

from pydantic import ValidationError

from lecturepilot.core.durable_files import atomic_write_json
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import IngestStatus


def read_status(paths: KnowledgePaths) -> IngestStatus:
    try:
        return IngestStatus.model_validate_json(paths.status.read_bytes())
    except (OSError, ValidationError):
        return IngestStatus(course_id=paths.course_id)


_LOCKS: dict[Path, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock(path: Path) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(path, threading.Lock())


def write_status(paths: KnowledgePaths, status: IngestStatus) -> None:
    """A material change during a job stays stale through its final progress write."""
    with _lock(paths.status):
        current = read_status(paths)
        payload = status.model_dump(mode="json")
        if status.job_id is not None and status.job_id == current.job_id and current.stale:
            payload["stale"] = True
        atomic_write_json(paths.status, payload)


def mark_stale(paths: KnowledgePaths) -> IngestStatus:
    """Flag an existing build without replacing concurrent job progress."""
    with _lock(paths.status):
        status = read_status(paths)
        if paths.status.exists() and not status.stale:
            status.stale = True
            atomic_write_json(paths.status, status.model_dump(mode="json"))
        return status


def record_rebuild(paths: KnowledgePaths, revision: str | None, seal_pending: bool) -> None:
    """Only publish the fields owned by an offline rebuild."""
    with _lock(paths.status):
        status = read_status(paths)
        status.revision = revision or status.revision
        status.seal_decision_pending = seal_pending
        atomic_write_json(paths.status, status.model_dump(mode="json"))


def uploads_fingerprint(paths: KnowledgePaths) -> frozenset[tuple[str, int, int]]:
    """Also detect changes made outside the upload routes during a build."""
    root = paths.uploads
    if not root.is_dir():
        return frozenset()
    return frozenset(
        (str(p.relative_to(root)), (st := p.stat()).st_size, st.st_mtime_ns)
        for p in root.rglob("*")
        if p.is_file()
    )
