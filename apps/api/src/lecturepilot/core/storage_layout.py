from __future__ import annotations

import re
from hashlib import sha256
from pathlib import Path


class StorageLayoutError(ValueError):
    """Raised when a logical storage id cannot be mapped to a safe path."""


class StorageLayout:
    """Path builder for the agent-visible LecturePilot storage image."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def user_key(self, user_id: str) -> str:
        return sha256(user_id.encode("utf-8")).hexdigest()[:24]

    def user_root(self, user_id: str) -> Path:
        return self.root / "users" / self.user_key(user_id)

    def user_memories_dir(self, user_id: str) -> Path:
        return self.user_root(user_id) / "memories"

    def user_course_root(self, user_id: str, course_id: str) -> Path:
        return self.user_root(user_id) / "courses" / safe_id(course_id)

    def user_course_memories_dir(self, user_id: str, course_id: str) -> Path:
        return self.user_course_root(user_id, course_id) / "memories"

    def user_lecture_root(self, user_id: str, course_id: str, lecture_id: str) -> Path:
        return self.user_course_root(user_id, course_id) / "lectures" / safe_id(lecture_id)

    def user_canvas_dir(self, user_id: str, course_id: str, lecture_id: str) -> Path:
        return self.user_lecture_root(user_id, course_id, lecture_id) / "canvas"

    def course_root(self, course_id: str) -> Path:
        return self.root / "courses" / safe_id(course_id)

    def course_source_root(self, course_id: str) -> Path:
        return self.course_root(course_id) / "source"

    def course_uploads_dir(self, course_id: str) -> Path:
        return self.course_source_root(course_id) / "uploads"

    def course_normalized_dir(self, course_id: str) -> Path:
        return self.course_source_root(course_id) / "normalized"

    def course_source_index_path(self, course_id: str) -> Path:
        return self.course_source_root(course_id) / "source-index.json"

    def course_canvas_dir(self, course_id: str, lecture_id: str) -> Path:
        return self.course_root(course_id) / "canvas" / "lectures" / safe_id(lecture_id)


def safe_id(value: str) -> str:
    # Even on case-insensitive volumes distinct accepted IDs must stay distinct.
    if not re.fullmatch(r"[a-z0-9_-]{1,120}", value):
        raise StorageLayoutError("Expected 1–120 lowercase ASCII letters, digits, _ or -.")
    return value
