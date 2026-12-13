"""No-follow, root-confined file access for learner study files (answers, photos, drafts,
lessons). A path whose components resolve elsewhere (a planted link) is refused, reads open
the leaf with O_NOFOLLOW, and new blobs are written through an exclusive random temporary
file that is flushed before it is renamed into place."""

from __future__ import annotations

import os
import secrets
import stat
from pathlib import Path

from lecturepilot.core.durable_files import ensure_durable_directory, fsync_directory

_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


class LinkedPath(OSError):
    """The path leaves its root through a link, or the leaf is not a regular file."""


def check_confined(path: Path, root: Path) -> None:
    try:
        expected = path.absolute().relative_to(root.absolute())
        actual = path.resolve().relative_to(root.resolve())
    except ValueError as error:
        raise LinkedPath(f"{path.name} is outside its root") from error
    if expected != actual:
        raise LinkedPath(f"{path.name} is reached through a link")


def read_bytes(path: Path, root: Path) -> bytes | None:
    """The file's bytes, or None when it does not exist."""
    check_confined(path, root)
    try:
        fd = os.open(path, os.O_RDONLY | _NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError as error:  # ELOOP: the leaf is a link
        raise LinkedPath(f"{path.name} cannot be opened safely") from error
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise LinkedPath(f"{path.name} is not a regular file")
        return handle.read()


def write_blob(path: Path, data: bytes, root: Path) -> None:
    """Write a content-addressed blob once (an existing regular file is kept)."""
    ensure_durable_directory(path.parent)
    check_confined(path, root)
    if path.exists() or path.is_symlink():
        if read_bytes(path, root) is not None:
            return
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        fsync_directory(path.parent)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def replace_bytes(path: Path, data: bytes, root: Path) -> None:
    """Atomically write or replace a confined regular file."""
    check_confined(path, root)  # before creating directories, so none appear outside
    ensure_durable_directory(path.parent)
    check_confined(path, root)
    if path.is_symlink():
        raise LinkedPath(f"{path.name} is a link")
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        fsync_directory(path.parent)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
