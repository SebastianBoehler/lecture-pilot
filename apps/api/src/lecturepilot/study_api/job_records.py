"""Small JSON status records of on-demand generations (areas, posters), confined to the
course directory and guarded by one lock per file so a check and its claim are atomic."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from uuid import uuid4

from lecturepilot.study_api.safe_files import LinkedPath, read_bytes, replace_bytes

_locks: dict[Path, threading.Lock] = {}
_guard = threading.Lock()


def lock_for(path: Path) -> threading.Lock:
    with _guard:
        return _locks.setdefault(path, threading.Lock())


def read_record(path: Path, root: Path) -> dict:
    """The record, or {} when it is missing, unreadable or reached through a link."""
    try:
        data = read_bytes(path, root)
        record = json.loads(data) if data is not None else {}
    except (LinkedPath, OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def write_record(path: Path, record: dict, root: Path) -> None:
    replace_bytes(path, json.dumps(record, ensure_ascii=False, sort_keys=True).encode(), root)


def new_generation() -> str:
    return uuid4().hex
