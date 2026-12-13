"""Validate multipart items independently, then commit accepted changes under the course lock."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
import unicodedata

from fastapi import HTTPException, UploadFile
from pydantic import BaseModel

from lecturepilot.core.durable_files import assert_single_link_regular
from lecturepilot.core.secure_upload import StagedCourseUpload, UploadChanges, stage_course_upload
from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.core.workspace import WorkspacePolicyError
from lecturepilot.core.workspace_fs import WorkspaceFSError, WorkspaceFS
from lecturepilot.courses.course_store import locked_course_state, read_course
from lecturepilot.courses.materials import Materials, material_list, upload_workspace
from lecturepilot.sources.source_index import read_course_source_index, write_course_source_index
from lecturepilot.sources.source_index_models import IndexedSourceFile


class UploadResult(BaseModel):
    path: str
    status: Literal["uploaded", "ignored", "rejected"]
    unchanged: bool = False
    error: str | None = None

    def reject(self, reason: str) -> None:
        self.status = "rejected"
        self.error = f"{self.path}: {reason}"


class UploadResponse(Materials):
    results: list[UploadResult]


def _desktop_metadata(path: str) -> bool:
    *directories, name = path.casefold().split("/")
    return (
        name in {".ds_store", "thumbs.db", "desktop.ini"}
        or name.startswith("._")
        or "__macosx" in directories
    )


def _stage(files: list[UploadFile], directory: Path):
    results: list[UploadResult] = []
    staged: dict[str, tuple[UploadResult, StagedCourseUpload]] = {}
    for file in files:
        path = unicodedata.normalize("NFC", file.filename or "")
        result = UploadResult(path=path, status="uploaded")
        results.append(result)
        if _desktop_metadata(path):
            result.status = "ignored"
            continue
        if path in staged:
            result.reject("Duplicate path in this upload.")
            continue
        try:
            item = stage_course_upload(file, quarantine_root=directory, requested_path=path)
            staged[path] = result, item
        except WorkspacePolicyError as exc:
            result.reject(str(exc))
        except OSError:
            result.reject("Could not stage file. Check free disk space and permissions.")
    return results, staged


def _unchanged(
    workspace: WorkspaceFS,
    path: str,
    staged: StagedCourseUpload,
    previous: IndexedSourceFile | None,
) -> bool:
    target = workspace.resolve(f"/uploads/{path}", for_write=True).path
    if not target.exists():
        return False
    assert_single_link_regular(target)
    if previous is None:
        raise WorkspacePolicyError("Path conflicts with another file on disk.")
    info = target.stat()
    return (
        previous.sha256 == staged.sha256
        and previous.size_bytes == info.st_size
        and previous.modified_ns == info.st_mtime_ns
    )


def upload_materials(
    layout: StorageLayout, course_id: str, files: list[UploadFile]
) -> UploadResponse:
    read_course(layout, course_id)
    with TemporaryDirectory(dir=layout.root, prefix=".upload-") as directory:
        changes = UploadChanges(Path(directory))
        results, staged = _stage(files, changes.staging)
        with locked_course_state(layout, course_id):
            index = read_course_source_index(layout, course_id)
            records = {item.path: item for item in index.files}
            workspace = upload_workspace(layout, course_id)
            path = results[0].path
            try:
                if staged:
                    changes.ensure_directory(layout.course_uploads_dir(course_id))
                for result, item in staged.values():
                    try:
                        path = result.path
                        if _unchanged(workspace, path, item, records.get(path)):
                            result.unchanged = True
                            continue
                        target = changes.promote(item, workspace)
                    except (WorkspaceFSError, WorkspacePolicyError) as exc:
                        result.reject(str(exc))
                        continue
                    except (FileExistsError, NotADirectoryError):
                        result.reject("A file blocks this folder path.")
                        continue
                    records[path] = IndexedSourceFile(
                        path=path,
                        kind=item.kind,
                        size_bytes=item.size_bytes,
                        sha256=item.sha256,
                        modified_ns=target.stat().st_mtime_ns,
                    )
                if changes.backups:
                    index.files = sorted(records.values(), key=lambda item: item.path)
                    index_path = layout.course_source_index_path(course_id)
                    changes.backup(index_path)
                    path = (
                        "source-index.json ("
                        + ", ".join(
                            row.path
                            for row in results
                            if row.status == "uploaded" and not row.unchanged
                        )
                        + ")"
                    )
                    write_course_source_index(index_path, index)
                listing = material_list(layout, course_id)
                return UploadResponse(**listing.model_dump(), results=results)
            except BaseException as exc:
                changes.rollback()
                if isinstance(exc, OSError):
                    raise HTTPException(500, f"{path}: Could not save the upload batch.") from exc
                raise
