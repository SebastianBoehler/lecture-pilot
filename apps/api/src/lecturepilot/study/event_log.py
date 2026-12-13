"""Append-only JSONL event store: one file per learner and course, the single source of truth.

Appends happen under an exclusive lock (a process-local mutex plus `flock` on a sidecar lock
file), are written with a single `O_APPEND` write and fsynced. Reads never skip a line: any
malformed or truncated line raises `EventLogCorruptError` with its line number.
"""

from __future__ import annotations

import fcntl
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from lecturepilot.study.events import (
    AnswerCommitted,
    StudyEvent,
    dump_event_json,
    parse_event_json,
    payload_digest,
)

_PROCESS_LOCKS: dict[Path, threading.Lock] = {}
_PROCESS_LOCKS_GUARD = threading.Lock()


class EventLogCorruptError(RuntimeError):
    """The log contains a line that is not a valid event. Never skipped silently."""


class EventConflictError(RuntimeError):
    """An event reuses an id (event or committed attempt) with a different payload."""


@dataclass(frozen=True)
class AppendResult:
    event: StudyEvent
    created: bool


def _process_lock(path: Path) -> threading.Lock:
    with _PROCESS_LOCKS_GUARD:
        return _PROCESS_LOCKS.setdefault(path, threading.Lock())


class EventLog:
    def __init__(self, path: Path) -> None:
        self.path = Path(path).resolve()
        self._lock_path = self.path.with_name(self.path.name + ".lock")

    def read(self) -> list[StudyEvent]:
        if not self.path.exists():
            return []
        data = self.path.read_bytes()
        events: list[StudyEvent] = []
        lines = data.split(b"\n")
        for number, raw in enumerate(lines, start=1):
            is_last = number == len(lines)
            if is_last and raw == b"":
                break
            if is_last:
                raise EventLogCorruptError(f"{self.path}: line {number} is truncated")
            try:
                events.append(parse_event_json(raw))
            except ValidationError as error:
                raise EventLogCorruptError(f"{self.path}: line {number}: {error}") from error
        return events

    def append(self, event: StudyEvent) -> AppendResult:
        """Append once. Re-sending an identical event (same event id, or the same committed
        attempt with the same payload digest) returns the stored event instead."""
        with self._locked():
            existing = self.read()
            duplicate = _find_duplicate(existing, event)
            if duplicate is not None:
                return AppendResult(event=duplicate, created=False)
            line = (dump_event_json(event) + "\n").encode("utf-8")
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                written = os.write(fd, line)
                if written != len(line):
                    raise OSError(f"short write to {self.path}: {written}/{len(line)} bytes")
                os.fsync(fd)
            finally:
                os.close(fd)
            return AppendResult(event=event, created=True)

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _process_lock(self.path):
            fd = os.open(self._lock_path, os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)


def _find_duplicate(existing: list[StudyEvent], event: StudyEvent) -> StudyEvent | None:
    digest = payload_digest(event)
    for stored in existing:
        same_id = stored.event_id == event.event_id
        same_commit = (
            isinstance(event, AnswerCommitted)
            and isinstance(stored, AnswerCommitted)
            and stored.attempt_id == event.attempt_id
        )
        if not (same_id or same_commit):
            continue
        if payload_digest(stored) != digest:
            what = "attempt" if same_commit else "event id"
            key = event.attempt_id if same_commit else event.event_id
            raise EventConflictError(f"{what} {key} already stored with a different payload")
        return stored
    return None
