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
from lecturepilot.core.workspace import WorkspacePolicy, WorkspacePolicyError
from lecturepilot.core.workspace_capability import CapabilityRoot, WorkspaceCapability
from lecturepilot.core.workspace_fs import WorkspaceFS, WorkspaceFSError
from lecturepilot.courses.course_store import locked_course_state, read_course
from lecturepilot.sources.source_index import indexed_course_files, read_course_source_index
from lecturepilot.sources.source_index_models import IndexedSourceFile


class Material(BaseModel):
    path: str
    kind: str
    size_bytes: int
    status: Literal["indexed", "error"] = "indexed"
    error: str | None = None


class Materials(BaseModel):
    files: list[Material]
    supported_uploads: list[CourseMaterialUploadType]


def _material(item: IndexedSourceFile, workspace: WorkspaceFS) -> Material:
    file = Material(path=item.path, kind=item.kind, size_bytes=item.size_bytes)
    try:
        WorkspacePolicy().validate_course_material_upload(path=item.path, size_bytes=0)
        target = workspace.resolve(f"/uploads/{item.path}").path
        assert_single_link_regular(target)
        info = target.stat()
        if info.st_mtime_ns != item.modified_ns or info.st_size != item.size_bytes:
            raise WorkspaceFSError("File changed outside LecturePilot. Upload it again.")
    except (OSError, WorkspaceFSError, WorkspacePolicyError) as exc:
        file.status = "error"
        reason = "File unavailable." if isinstance(exc, OSError) else str(exc)
        file.error = f"{item.path}: {reason}"
    return file


def material_list(
    layout: StorageLayout, course_id: str, hashes: dict[str, str] | None = None
) -> Materials:
    if hashes is not None:
        indexed_course_files(layout=layout, course_id=course_id, known_hashes=hashes)
    items = read_course_source_index(layout, course_id).files
    root = CapabilityRoot("/uploads", layout.course_uploads_dir(course_id))
    workspace = WorkspaceFS(WorkspaceCapability((root,)))
    return Materials(
        files=[_material(item, workspace) for item in items],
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
