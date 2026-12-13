"""Filesystem course metadata. Lock the existing course directory for reads and changes."""

from contextlib import contextmanager
from datetime import UTC, date, datetime
import fcntl
import os
import re
import shutil
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from lecturepilot.core.durable_files import (
    atomic_write_json,
    ensure_durable_directory,
    fsync_directory,
)
from lecturepilot.core.workspace_fs import WorkspaceFSError
from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.sources.source_index import read_course_source_index


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Language = Literal["en", "de"]


class ExamFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exam_date: date | None = None
    daily_minutes: int | None = Field(default=None, strict=True, ge=1, le=1440)
    exam_notes: str | None = Field(default=None, max_length=10000)

    @field_validator("exam_date", mode="before")
    @classmethod
    def check_date(cls, value):
        if (
            value is not None
            and not isinstance(value, date)
            and (
                not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
            )
        ):
            raise ValueError("Expected a date in YYYY-MM-DD format.")
        return value


class CourseInput(ExamFields):
    title: Title
    language: Language


class CoursePatch(ExamFields):
    title: Title | None = None
    language: Language | None = None

    @field_validator("title", "language")
    @classmethod
    def require_value(cls, value):
        if value is None:
            raise ValueError("Title and language cannot be cleared.")
        return value


class Course(CourseInput):
    id: str
    created_at: AwareDatetime | None = None


class CourseSummary(Course):
    created_at: AwareDatetime | None = Field(default=None, exclude=True)
    material_count: int


class CourseError(BaseModel):
    id: str
    error: str


def _course_root(layout: StorageLayout, course_id: str):
    if not re.fullmatch("[0-9a-f]{32}", course_id):
        raise HTTPException(404, "Course not found.")
    root = layout.course_root(course_id)
    if root.parent.is_symlink() or root.is_symlink():
        raise WorkspaceFSError("Course directories cannot be symbolic links.")
    return root


def read_course(layout: StorageLayout, course_id: str) -> Course:
    root = _course_root(layout, course_id)
    path = root / "course.json"
    if path.is_symlink():
        raise WorkspaceFSError("Course metadata cannot be a symbolic link.")
    if not path.is_file():
        raise HTTPException(404, "Course not found.")
    if any(
        p.is_symlink()
        for p in (
            layout.course_source_root(course_id),
            layout.course_uploads_dir(course_id),
            layout.course_source_index_path(course_id),
        )
    ):
        raise WorkspaceFSError("Source paths cannot be symbolic links.")
    try:
        course = Course.model_validate_json(path.read_bytes())
    except ValueError as exc:
        raise HTTPException(500, "Invalid course metadata.") from exc
    if course.id != course_id:
        raise HTTPException(500, "Course metadata does not match the workspace.")
    return course


@contextmanager
def locked_course_state(layout: StorageLayout, course_id: str):
    root = _course_root(layout, course_id)
    try:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise HTTPException(404, "Course not found.") from exc
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield read_course(layout, course_id)
    finally:
        os.close(fd)


def _save(layout: StorageLayout, course: Course) -> None:
    atomic_write_json(layout.course_root(course.id) / "course.json", course.model_dump(mode="json"))


def create_course(layout: StorageLayout, data: CourseInput) -> CourseSummary:
    course = Course(id=uuid4().hex, created_at=datetime.now(UTC), **data.model_dump())
    root = _course_root(layout, course.id)
    ensure_durable_directory(root.parent)
    root.mkdir(mode=0o700)
    fsync_directory(root.parent)
    _save(layout, course)
    return CourseSummary(**course.model_dump(), material_count=0)


def summary(layout: StorageLayout, course: Course) -> CourseSummary:
    files = read_course_source_index(layout, course.id).files
    return CourseSummary(**course.model_dump(), material_count=len(files))


def list_courses(layout: StorageLayout) -> list[CourseSummary | CourseError]:
    result: list[CourseSummary] = []
    errors: list[CourseError] = []
    for path in sorted((layout.root / "courses").glob("*/course.json")):
        try:
            with locked_course_state(layout, path.parent.name) as course:
                result.append(summary(layout, course))
        except HTTPException as exc:
            if exc.status_code != 404:
                errors.append(CourseError(id=path.parent.name, error=exc.detail))
            # A concurrent delete can remove the directory before we acquire its lock.
        except WorkspaceFSError as exc:
            errors.append(CourseError(id=path.parent.name, error=str(exc)))
        except OSError:
            errors.append(CourseError(id=path.parent.name, error="Cannot read course files."))
    result.sort(key=lambda row: (row.created_at is None, row.created_at, row.id))
    return [*result, *errors]


def update_course(layout: StorageLayout, course_id: str, patch: CoursePatch) -> CourseSummary:
    with locked_course_state(layout, course_id) as course:
        updated = course.model_copy(update=patch.model_dump(exclude_unset=True))
        _save(layout, updated)
        return summary(layout, updated)


def delete_course(layout: StorageLayout, course_id: str, user_id: str) -> None:
    with locked_course_state(layout, course_id):
        personal = layout.user_course_root(user_id, course_id)
        if personal.exists():
            shutil.rmtree(personal)
        shutil.rmtree(layout.course_root(course_id))
