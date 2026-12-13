"""Read the saved file index and report material problems without rewriting it."""

import unicodedata
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel

from lecturepilot.core.durable_files import assert_single_link_regular, fsync_directory
from lecturepilot.core.models import CourseMaterialUploadType
from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.core.workspace import WorkspacePolicy, WorkspacePolicyError
from lecturepilot.core.workspace_capability import CapabilityRoot, WorkspaceCapability
from lecturepilot.core.workspace_fs import WorkspaceFS, WorkspaceFSError
from lecturepilot.courses.course_store import locked_course_state
from lecturepilot.sources.source_index import read_course_source_index, write_course_source_index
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


def upload_workspace(layout: StorageLayout, course_id: str) -> WorkspaceFS:
    root = CapabilityRoot("/uploads", layout.course_uploads_dir(course_id), writable=True)
    return WorkspaceFS(WorkspaceCapability((root,)))


def material_list(layout: StorageLayout, course_id: str) -> Materials:
    items = read_course_source_index(layout, course_id).files
    workspace = upload_workspace(layout, course_id)
    return Materials(
        files=[_material(item, workspace) for item in items],
        supported_uploads=[
            CourseMaterialUploadType(suffix=suffix, kind=kind, max_bytes=size)
            for suffix, (kind, size) in sorted(
                WorkspacePolicy.allowed_course_material_uploads.items()
            )
        ],
    )


def delete_material(layout: StorageLayout, course_id: str, path: str) -> None:
    path = unicodedata.normalize("NFC", path)
    try:
        WorkspacePolicy().validate_course_material_upload(path=path, size_bytes=0)
        with locked_course_state(layout, course_id):
            index = read_course_source_index(layout, course_id)
            remaining = [item for item in index.files if item.path != path]
            if len(remaining) == len(index.files):
                raise HTTPException(404, f"{path}: Material not found.")
            target = upload_workspace(layout, course_id).resolve(f"/uploads/{path}").path
            assert_single_link_regular(target)
            target.unlink()
            fsync_directory(target.parent)
            index.files = remaining
            write_course_source_index(layout.course_source_index_path(course_id), index)
    except (WorkspacePolicyError, WorkspaceFSError) as exc:
        raise HTTPException(400, f"{path}: {exc}") from exc
    except OSError as exc:
        raise HTTPException(500, f"{path}: Could not remove material.") from exc
