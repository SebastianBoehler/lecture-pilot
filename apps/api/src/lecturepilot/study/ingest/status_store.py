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
