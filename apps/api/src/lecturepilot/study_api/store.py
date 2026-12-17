"""Synchronous access to one learner's study data. Call from worker threads only (FastAPI runs
`def` routes in a thread pool; async code uses `run_in_threadpool`).

The event log stays the single source of learner truth; side files hold content that events
only reference (answers, served hint text, grade job state, mock drafts). Mutating sequences
on one course run under a per-course lock so check-then-append stays consistent.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4
from weakref import WeakValueDictionary

from fastapi import HTTPException

from lecturepilot.core.durable_files import atomic_write_json
from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.courses.course_store import Course as CourseRecord
from lecturepilot.courses.course_store import read_course
from lecturepilot.study.event_log import EventLog
from lecturepilot.study.event_rules import EventRejectedError
from lecturepilot.study.events import StudyEvent
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import MaterialsFile
from lecturepilot.study.ingest.snapshot_store import read_materials, read_snapshot
from lecturepilot.study.knowledge import Course, Item, KnowledgeSnapshot
from lecturepilot.study.learner_state import LearnerState
from lecturepilot.study.publish import published
from lecturepilot.study.replay import replay
from lecturepilot.study_api.paths import StudyPaths
from lecturepilot.study_api.settings import read_settings

_SNAPSHOTS: dict[str, tuple[tuple, KnowledgeSnapshot]] = {}
_SNAPSHOT_GUARD = threading.Lock()
_COURSE_LOCKS: WeakValueDictionary[tuple[Path, str, str], threading.RLock] = WeakValueDictionary()


def evict_snapshot(paths: KnowledgePaths) -> None:
    with _SNAPSHOT_GUARD:
        _SNAPSHOTS.pop(str(paths.root), None)


def now() -> datetime:
    return datetime.now(UTC)


def new_id(prefix: str) -> str:
    return prefix + uuid4().hex


def read_json(path: Path) -> Any | None:
    if not path.is_file() or path.is_symlink():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, value: Any) -> None:
    atomic_write_json(path, value)


class StudyStore:
    def __init__(self, layout: StorageLayout, user_id: str, session_id: str) -> None:
        self.layout = layout
        self.user_id = user_id
        self.session_id = session_id

    # -- courses and knowledge --------------------------------------------------------------
    def course(self, course_id: str) -> CourseRecord:
        return read_course(self.layout, course_id)

    def paths(self, course_id: str) -> StudyPaths:
        self.course(course_id)
        return StudyPaths(self.layout, self.user_id, course_id)

    def knowledge_paths(self, course_id: str) -> KnowledgePaths:
        return KnowledgePaths(self.layout, course_id)

    def study_course(self, course_id: str) -> Course:
        record = self.course(course_id)
        return Course(
            id=record.id,
            title=record.title,
            language=record.language,
            exam_date=record.exam_date,
            daily_minutes=record.daily_minutes,
            exam_notes=record.exam_notes or "",
        )

    def snapshot(self, course_id: str) -> KnowledgeSnapshot | None:
        paths = self.knowledge_paths(course_id)
        try:
            stamp = tuple(
                (info.st_ino, info.st_mtime_ns, info.st_ctime_ns, info.st_size)
                for info in (paths.revision.lstat(), paths.materials.lstat())
            )
        except OSError:
            return None
        with _SNAPSHOT_GUARD:
            cached = _SNAPSHOTS.get(str(paths.root))
        if cached is not None and cached[0] == stamp:
            return cached[1]
        snapshot = read_snapshot(paths)
        if snapshot is not None:
            with _SNAPSHOT_GUARD:
                _SNAPSHOTS[str(paths.root)] = (stamp, snapshot)
        return snapshot

    def require_snapshot(self, course_id: str) -> KnowledgeSnapshot:
        snapshot = self.snapshot(course_id)
        if snapshot is None:
            raise HTTPException(409, "Build the knowledge base for this course first.")
        return snapshot

    def materials(self, course_id: str) -> MaterialsFile:
        return read_materials(self.knowledge_paths(course_id))

    def item(self, course_id: str, item_id: str, revision: int | None = None) -> Item:
        snapshot = self.require_snapshot(course_id)
        found = (
            snapshot.item(item_id)
            if revision is None
            else snapshot.item_revision(item_id, revision)
        )
        if found is None:
            raise HTTPException(404, "Item not found.")
        return found

    # -- events ------------------------------------------------------------------------------
    def log(self, course_id: str) -> EventLog:
        return EventLog(self.paths(course_id).events)

    def events(self, course_id: str) -> list[StudyEvent]:
        return self.log(course_id).read()

    def published_events(self, course_id: str) -> list[StudyEvent]:
        """The log as learner-facing views may replay it (`study.publish`)."""
        return published(self.events(course_id))

    def timezone(self) -> str:
        """The learner's local zone for study days (mastery needs a later local day)."""
        return read_settings(self.layout).timezone

    def state(self, course_id: str, at: datetime | None = None) -> LearnerState:
        snapshot = self.require_snapshot(course_id)
        return replay(self.published_events(course_id), snapshot, at or now(), self.timezone())

    def event(self, cls: type, course_id: str, item: Item | None = None, **fields) -> StudyEvent:
        return cls(
            event_id=new_id("e"),
            ts=fields.pop("ts", None) or now(),
            course_id=course_id,
            item_id=item.id if item is not None else fields.pop("item_id", None),
            item_revision=item.revision if item is not None else fields.pop("item_revision", None),
            session_id=self.session_id,
            **fields,
        )

    def append(self, course_id: str, event: StudyEvent) -> StudyEvent:
        try:
            return self.log(course_id).append(event).event
        except EventRejectedError as error:
            raise HTTPException(409, str(error)) from error

    def lock(self, course_id: str) -> threading.RLock:
        key = (self.layout.root, self.user_id, course_id)
        with _SNAPSHOT_GUARD:
            return _COURSE_LOCKS.setdefault(key, threading.RLock())

    def course_ids(self) -> list[str]:
        root = self.layout.root / "courses"
        if not root.is_dir():
            return []
        return sorted(p.parent.name for p in root.glob("*/course.json"))
