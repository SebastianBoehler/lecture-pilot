from __future__ import annotations

import hashlib
from pathlib import Path

from lecturepilot.core.workspace_fs import WorkspaceFSError

from lecturepilot.core.durable_files import atomic_write_text
from lecturepilot.sources.source_bundle import SourceBundleFile, scan_source_bundle
from lecturepilot.sources.source_index_models import CourseSourceIndex, IndexedSourceFile
from lecturepilot.core.storage_layout import StorageLayout


HASH_CHUNK_BYTES = 1024 * 1024


def read_course_source_index(layout: StorageLayout, course_id: str) -> CourseSourceIndex:
    return _read_index(layout.course_source_index_path(course_id), course_id)


def indexed_course_files(
    *,
    layout: StorageLayout,
    course_id: str,
    known_hashes: dict[str, str] | None = None,
) -> list[SourceBundleFile]:
    index = refresh_course_source_index(
        course_id=course_id,
        uploads_dir=layout.course_uploads_dir(course_id),
        index_path=layout.course_source_index_path(course_id),
        known_hashes=known_hashes,
    )
    return [item.as_bundle_file() for item in index.files]


def refresh_course_source_index(
    *,
    course_id: str,
    uploads_dir: Path,
    index_path: Path,
    known_hashes: dict[str, str] | None = None,
) -> CourseSourceIndex:
    existing = _read_index(index_path, course_id)
    previous = {item.path: item for item in existing.files}
    known_hashes = known_hashes or {}
    files = [
        _indexed_file(uploads_dir, item, previous.get(item.path), known_hashes.get(item.path))
        for item in scan_source_bundle(uploads_dir)
    ]
    index = CourseSourceIndex(course_id=course_id, files=files)
    if existing != index:
        _write_index(index_path, index)
    return index


def _indexed_file(
    uploads_dir: Path,
    item: SourceBundleFile,
    previous: IndexedSourceFile | None,
    known_hash: str | None,
) -> IndexedSourceFile:
    path = uploads_dir / item.path
    modified_ns = path.stat().st_mtime_ns
    unchanged = (
        previous is not None
        and previous.kind == item.kind
        and previous.size_bytes == item.size_bytes
        and previous.modified_ns == modified_ns
    )
    # Uploads supply their one-pass hash; unchanged files reuse the persisted hash.
    digest = known_hash or (previous.sha256 if unchanged else _sha256(path))
    return IndexedSourceFile(
        path=item.path,
        kind=item.kind,
        size_bytes=item.size_bytes,
        sha256=digest,
        modified_ns=modified_ns,
    )


def _read_index(path: Path, course_id: str) -> CourseSourceIndex:
    try:
        index = CourseSourceIndex.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return CourseSourceIndex(course_id=course_id)
    except (OSError, ValueError) as exc:
        raise WorkspaceFSError("Cannot read source-index.json.") from exc
    if index.course_id != course_id:
        raise WorkspaceFSError("Course ID mismatch in source-index.json.")
    return index


def _write_index(path: Path, index: CourseSourceIndex) -> None:
    atomic_write_text(path, index.model_dump_json(indent=2))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()
