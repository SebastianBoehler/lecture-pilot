"""The per-course ingestion status file (no course text, no private item data)."""

from __future__ import annotations

from pydantic import ValidationError

from lecturepilot.core.durable_files import atomic_write_json
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import IngestStatus


def read_status(paths: KnowledgePaths) -> IngestStatus:
    try:
        return IngestStatus.model_validate_json(paths.status.read_bytes())
    except (OSError, ValidationError):
        return IngestStatus(course_id=paths.course_id)


def write_status(paths: KnowledgePaths, status: IngestStatus) -> None:
    atomic_write_json(paths.status, status.model_dump(mode="json"))


def mark_stale(paths: KnowledgePaths) -> None:
    """Flag a built course whose materials changed; a never-built course has nothing to flag."""
    if not paths.status.exists():
        return
    status = read_status(paths)
    if not status.stale:
        status.stale = True
        write_status(paths, status)


def uploads_fingerprint(paths: KnowledgePaths) -> frozenset[tuple[str, int, int]]:
    """Cheap change marker for the uploads folder, so a build can tell whether materials
    changed while it ran (the route's stale flag is overwritten by the job's own status)."""
    root = paths.uploads
    if not root.is_dir():
        return frozenset()
    return frozenset(
        (str(p.relative_to(root)), (st := p.stat()).st_size, st.st_mtime_ns)
        for p in root.rglob("*")
        if p.is_file()
    )
