from __future__ import annotations

from dataclasses import dataclass
import hashlib
import logging
import os
from pathlib import Path, PurePosixPath
import secrets
import shutil
from zlib import error as ZlibError
from zipfile import BadZipFile, LargeZipFile, ZipFile

from fastapi import UploadFile

from lecturepilot.core.durable_files import (
    assert_single_link_regular,
    ensure_durable_directory,
    fsync_directory,
)
from lecturepilot.sources.course_material_formats import (
    COURSE_MATERIAL_FORMATS,
    OOXML_REQUIRED_PARTS,
)
from lecturepilot.core.workspace import WorkspacePolicy, WorkspacePolicyError
from lecturepilot.core.workspace_fs import WorkspaceFS


@dataclass(frozen=True)
class StagedCourseUpload:
    relative_path: PurePosixPath
    quarantine_path: Path
    kind: str
    size_bytes: int
    sha256: str


def stage_course_upload(
    upload: UploadFile,
    *,
    quarantine_root: Path,
    requested_path: str,
) -> StagedCourseUpload:
    policy = WorkspacePolicy()
    checked = policy.validate_course_material_upload(
        path=requested_path,
        size_bytes=0,
    )
    relative = PurePosixPath(requested_path)
    ensure_durable_directory(quarantine_root)
    quarantine_path = quarantine_root / f"{secrets.token_hex(16)}.part"
    size = 0
    digest = hashlib.sha256()
    header = bytearray()
    try:
        with quarantine_path.open("xb") as handle:
            while chunk := upload.file.read(1024 * 1024):
                size += len(chunk)
                if size > checked.max_bytes:
                    raise WorkspacePolicyError(
                        f"{relative.suffix.lower()} files are limited to {checked.max_bytes} bytes."
                    )
                if len(header) < 8192:
                    header.extend(chunk[: 8192 - len(header)])
                digest.update(chunk)
                handle.write(chunk)
            handle.flush()
            os.fsync(handle.fileno())
        _validate_content(
            relative.suffix.lower(),
            bytes(header),
            upload.content_type,
            staged_path=quarantine_path,
        )
        return StagedCourseUpload(
            relative_path=relative,
            quarantine_path=quarantine_path,
            kind=checked.kind,
            size_bytes=size,
            sha256=digest.hexdigest(),
        )
    except BaseException:
        quarantine_path.unlink(missing_ok=True)
        raise


class UploadChanges:
    """Track changes before promotion so even a failed directory flush can be undone."""

    def __init__(self, staging: Path) -> None:
        self.staging = staging
        self.backups: dict[Path, Path | None] = {}
        self.directories: list[Path] = []

    def ensure_directory(self, directory: Path) -> None:
        missing = []
        while not directory.exists():
            missing.append(directory)
            directory = directory.parent
        if missing:
            self.directories.extend(reversed(missing))
            ensure_durable_directory(missing[0])

    def backup(self, target: Path) -> None:
        backup = None
        if target.exists():
            assert_single_link_regular(target)
            backup = self.staging / f"{len(self.backups)}.previous"
            shutil.copy2(target, backup)
        self.backups[target] = backup

    def promote(self, staged: StagedCourseUpload, workspace: WorkspaceFS) -> Path:
        logical = f"/uploads/{staged.relative_path}"
        target = workspace.resolve(logical, for_write=True).path
        self.ensure_directory(target.parent)
        target = workspace.resolve(logical, for_write=True).path
        self.backup(target)
        staged.quarantine_path.replace(target)
        fsync_directory(target.parent)
        fsync_directory(self.staging)
        return target

    def rollback(self) -> None:
        for target, backup in reversed(self.backups.items()):
            try:
                if backup is None:
                    target.unlink(missing_ok=True)
                else:
                    backup.replace(target)
            except OSError:
                logging.exception("Could not restore %s", target)
        for directory in reversed(self.directories):
            try:
                directory.rmdir()
            except OSError:
                logging.exception("Could not remove upload directory %s", directory)


def _validate_content(
    suffix: str,
    header: bytes,
    declared_type: str | None,
    *,
    staged_path: Path | None = None,
) -> None:
    if not header:
        raise WorkspacePolicyError("Empty course material files are not accepted.")
    checked_content = staged_path.read_bytes() if suffix == ".svg" and staged_path else header
    lowered = checked_content.lower().lstrip()
    valid = _matches_signature(suffix, header, lowered, staged_path=staged_path)
    if not valid:
        raise WorkspacePolicyError("File contents do not match the requested file type.")
    allowed_types = COURSE_MATERIAL_FORMATS[suffix].media_types
    declared = (declared_type or "").split(";", 1)[0].strip().lower()
    if declared and declared != "application/octet-stream" and declared not in allowed_types:
        raise WorkspacePolicyError("Declared media type does not match the requested file type.")


def _matches_signature(
    suffix: str,
    header: bytes,
    lowered: bytes,
    *,
    staged_path: Path | None,
) -> bool:
    family = COURSE_MATERIAL_FORMATS[suffix].content_family
    if family == "pdf":
        return header.startswith(b"%PDF-")
    if family == "png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if family == "jpeg":
        return header.startswith(b"\xff\xd8\xff")
    if family == "gif":
        return header.startswith((b"GIF87a", b"GIF89a"))
    if family == "webp":
        return header.startswith(b"RIFF") and header[8:12] == b"WEBP"
    if family == "matroska":
        return header.startswith(b"\x1aE\xdf\xa3")
    if family == "avi":
        return header.startswith(b"RIFF") and header[8:12] == b"AVI "
    if family == "mp4":
        return len(header) >= 12 and header[4:8] == b"ftyp"
    if family == "svg":
        forbidden = (b"<script", b"<!doctype", b"<!entity", b"javascript:", b"http://", b"https://")
        return b"<svg" in lowered[:2048] and not any(value in lowered for value in forbidden)
    if family == "json":
        return lowered.startswith((b"{", b"[")) and b"\x00" not in header
    if family == "text":
        return _looks_like_text(header)
    if family in OOXML_REQUIRED_PARTS and staged_path:
        return _matches_ooxml(staged_path, family=family)
    return False


def _matches_ooxml(path: Path, *, family: str) -> bool:
    required_part, required_type = OOXML_REQUIRED_PARTS[family]
    try:
        with ZipFile(path) as archive:
            members = archive.infolist()
            names = {item.filename for item in members}
            if (
                len(members) > 10_000
                or "[Content_Types].xml" not in names
                or required_part not in names
                or any(item.flag_bits & 1 for item in members)
                or any("vbaproject.bin" in item.filename.lower() for item in members)
            ):
                return False
            content_types_info = archive.getinfo("[Content_Types].xml")
            if content_types_info.file_size > 1024 * 1024:
                return False
            content_types = archive.read(content_types_info).lower()
    except (
        BadZipFile,
        LargeZipFile,
        KeyError,
        OSError,
        RuntimeError,
        ZlibError,
        EOFError,
        ValueError,
    ):
        return False
    return required_type.encode() in content_types and b"macroenabled" not in content_types


def _looks_like_text(header: bytes) -> bool:
    if b"\x00" in header:
        return False
    allowed_controls = {9, 10, 13}
    controls = sum(byte < 32 and byte not in allowed_controls or byte == 127 for byte in header)
    return controls / len(header) <= 0.01
