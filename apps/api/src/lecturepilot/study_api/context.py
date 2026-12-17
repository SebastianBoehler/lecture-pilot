"""Per-app study services and the per-request store dependency."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from fastapi import Depends, Request

from lecturepilot.core.local_owner import LocalContext, request_context
from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.study_api.grade_jobs import GradeJobs
from lecturepilot.study_api.keyed_jobs import KeyedJobs
from lecturepilot.study_api.lesson_jobs import LESSON_CONCURRENCY
from lecturepilot.study_api.model_seam import StudyModels
from lecturepilot.study_api.store import StudyStore


@dataclass
class StudyServices:
    layout: StorageLayout
    models: StudyModels
    grades: GradeJobs
    session_id: str = field(default_factory=lambda: "srv-" + uuid4().hex[:12])
    lessons: KeyedJobs = field(default_factory=lambda: KeyedJobs(concurrency=LESSON_CONCURRENCY))
    areas: KeyedJobs = field(default_factory=lambda: KeyedJobs(concurrency=1))
    posters: KeyedJobs = field(default_factory=lambda: KeyedJobs(concurrency=2))
    voice: Any = field(default_factory=lambda: _voice_calls())
    realtime: Callable[[], Any] = field(default_factory=lambda: _realtime_factory())


def _voice_calls():
    from lecturepilot.study_api.voice_call import VoiceCalls

    return VoiceCalls()


def _realtime_factory():
    from lecturepilot.llm.realtime import realtime_client

    return realtime_client


def services(request: Request) -> StudyServices:
    return request.app.state.study


def study_store(request: Request, context: LocalContext = Depends(request_context)) -> StudyStore:
    study: StudyServices = request.app.state.study
    return StudyStore(study.layout, context.user_id, study.session_id)
