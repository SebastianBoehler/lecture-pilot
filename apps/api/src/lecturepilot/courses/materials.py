"""Stage the entire batch before taking the course lock. Never overwrite another upload."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from fastapi import HTTPException, UploadFile
from pydantic import BaseModel

from lecturepilot.core.durable_files import assert_single_link_regular, fsync_directory
from lecturepilot.core.models import CourseMaterialUploadType
from lecturepilot.core.secure_upload import promote_course_upload, stage_course_upload
from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.core.workspace import WorkspacePolicy
from lecturepilot.courses.course_store import locked_course_state, read_course
from lecturepilot.sources.source_index import indexed_course_files


class Material(BaseModel):
    path: str
    kind: str
    size_bytes: int
    status: Literal["indexed"] = "indexed"
    error: str | None = None


class Materials(BaseModel):
    files: list[Material]
    supported_uploads: list[CourseMaterialUploadType]


def material_list(
    layout: StorageLayout, course_id: str, hashes: dict[str, str] | None = None
) -> Materials:
    items = indexed_course_files(layout=layout, course_id=course_id, known_hashes=hashes)
    return Materials(
        files=[Material(path=f.path, kind=f.kind, size_bytes=f.size_bytes) for f in items],
        supported_uploads=[
            CourseMaterialUploadType(suffix=suffix, kind=kind, max_bytes=size)
            for suffix, (kind, size) in sorted(
                WorkspacePolicy.allowed_course_material_uploads.items()
            )
        ],
    )


def upload_materials(layout: StorageLayout, course_id: str, files: list[UploadFile]) -> Materials:
    read_course(layout, course_id)
    with TemporaryDirectory(dir=layout.root, prefix=".upload-") as directory:
        staged = [
            stage_course_upload(
                file, quarantine_root=Path(directory), requested_path=file.filename or ""
            )
            for file in files
        ]
        with locked_course_state(layout, course_id):
            root = layout.course_uploads_dir(course_id)
            hashes = {}
            try:
                for item in staged:
                    stored = promote_course_upload(item, uploads_root=root)
                    hashes[stored.path] = stored.sha256
                return material_list(layout, course_id, hashes)
            except Exception:
                for path in hashes:
                    (root / path).unlink()
                raise


def delete_material(layout: StorageLayout, course_id: str, path: str) -> None:
    WorkspacePolicy().validate_course_material_upload(path=path, size_bytes=0)
    with locked_course_state(layout, course_id):
        files = indexed_course_files(layout=layout, course_id=course_id)
        if not any(item.path == path for item in files):
            raise HTTPException(404, "Material not found.")
        target = layout.course_uploads_dir(course_id) / path
        assert_single_link_regular(target)
        target.unlink()
        fsync_directory(target.parent)
        indexed_course_files(layout=layout, course_id=course_id)
