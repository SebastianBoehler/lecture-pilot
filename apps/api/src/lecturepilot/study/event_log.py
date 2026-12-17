"""Append-only JSONL event store: one file per learner and course, the single source of truth.

Reads and appends run under an exclusive lock (a process-local mutex plus `flock` on a
sidecar lock file). The committed boundary is the last newline: an append writes one complete
line after it, fsyncs the file (and the directory when the file is new) and only then
acknowledges. A failed write or sync is rolled back to the boundary before the error is
raised, so a retry writes again. Bytes after the boundary can only come from an append that
was never acknowledged (a crash mid-write); reads ignore them and the next append removes them.
Any malformed newline-terminated line raises `EventLogCorruptError` with its line number.
"""

from __future__ import annotations

import fcntl
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from weakref import WeakValueDictionary

from pydantic import ValidationError

from lecturepilot.study.event_rules import check_append
from lecturepilot.study.events import (
    AnswerCommitted,
    ItemIssued,
    StudyEvent,
    dump_event_json,
    parse_event_json,
    payload_digest,
)

_PROCESS_LOCKS: WeakValueDictionary[Path, threading.Lock] = WeakValueDictionary()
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
        if not self.path.exists():  # nothing acknowledged yet; do not create the directory
            return []
        with self._locked():
            return self._load()[0]

    def append(self, event: StudyEvent) -> AppendResult:
        """Append once. Re-sending an identical event (same event id, or the same issued or
        committed attempt with the same payload digest) returns the stored event after
        making sure it is durable. Events that contradict the log raise `EventRejectedError`."""
        line = (dump_event_json(event) + "\n").encode("utf-8")
        with self._locked():
            existing, boundary, size = self._load()
            duplicate = _find_duplicate(existing, event)
            if duplicate is not None:
                if boundary:
                    self._sync(self.path)
                    self._sync(self.path.parent)
                return AppendResult(event=duplicate, created=False)
            check_append(existing, event)
            created = not self.path.exists()
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT, 0o600)
            try:
                if size != boundary:
                    os.ftruncate(fd, boundary)  # drop an unacknowledged partial append
                self._write_line(fd, boundary, line)
            finally:
                os.close(fd)
            if created:
                self._sync(self.path.parent)
            return AppendResult(event=event, created=True)

    def _load(self) -> tuple[list[StudyEvent], int, int]:
        """(committed events, committed byte length, file size)."""
        if not self.path.exists():
            return [], 0, 0
        data = self.path.read_bytes()
        boundary = data.rfind(b"\n") + 1
        events: list[StudyEvent] = []
        for number, raw in enumerate(data[:boundary].split(b"\n")[:-1], start=1):
            try:
                events.append(parse_event_json(raw))
            except ValidationError as error:
                raise EventLogCorruptError(f"{self.path}: line {number}: {error}") from error
        return events, boundary, len(data)

    def _write_line(self, fd: int, boundary: int, line: bytes) -> None:
        try:
            os.lseek(fd, boundary, os.SEEK_SET)
            view = memoryview(line)
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise OSError(f"no progress writing {self.path}")
                view = view[written:]
            os.fsync(fd)
        except BaseException:
            try:  # roll back to the committed boundary so a retry writes again
                os.ftruncate(fd, boundary)
                os.fsync(fd)
            except OSError:
                pass
            raise

    @staticmethod
    def _sync(path: Path) -> None:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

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
    """Both identities (event id and issued/committed attempt) must agree before a retry
    is accepted as a duplicate."""
    digest = payload_digest(event)
    by_id = next((e for e in existing if e.event_id == event.event_id), None)
    by_attempt = None
    if isinstance(event, (AnswerCommitted, ItemIssued)):
        by_attempt = next(
            (
                e
                for e in existing
                if type(e) is type(event) and e.attempt_id == event.attempt_id  # type: ignore[union-attr]
            ),
            None,
        )
    if by_id is not None and payload_digest(by_id) != digest:
        raise EventConflictError(
            f"event id {event.event_id} already stored with a different payload"
        )
    if by_attempt is not None and payload_digest(by_attempt) != digest:
        raise EventConflictError(
            f"attempt {by_attempt.attempt_id} already stored with a different payload"  # type: ignore[union-attr]
        )
    if by_id is not None and by_attempt is not None and by_id is not by_attempt:
        raise EventConflictError(f"event id {event.event_id} names a different stored event")
    return by_attempt or by_id
