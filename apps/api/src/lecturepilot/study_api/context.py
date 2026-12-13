"""Per-app study services and the per-request store dependency."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4

from fastapi import Depends, Request

from lecturepilot.core.local_owner import LocalContext, request_context
from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.study_api.grade_jobs import GradeJobs
from lecturepilot.study_api.lesson_jobs import LessonJobs
from lecturepilot.study_api.model_seam import StudyModels
from lecturepilot.study_api.store import StudyStore


@dataclass
class StudyServices:
    layout: StorageLayout
    models: StudyModels
    grades: GradeJobs
    session_id: str = field(default_factory=lambda: "srv-" + uuid4().hex[:12])
    lessons: LessonJobs = field(default_factory=LessonJobs)


def services(request: Request) -> StudyServices:
    return request.app.state.study


def study_store(request: Request, context: LocalContext = Depends(request_context)) -> StudyStore:
    study: StudyServices = request.app.state.study
    return StudyStore(study.layout, context.user_id, study.session_id)
