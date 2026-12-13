"""Register the study HTTP layer on the app (docs/study-api.md)."""

from __future__ import annotations

from fastapi import FastAPI

from lecturepilot.study_api import (
    routes_areas,
    routes_attempts,
    routes_knowledge,
    routes_lessons,
    routes_mocks,
    routes_plan,
    routes_posters,
    routes_progress,
    routes_tutor,
    routes_voice,
    routes_worksheets,
)
from lecturepilot.study_api.context import StudyServices
from lecturepilot.study_api.errors import register_error_handlers
from lecturepilot.study_api.grade_jobs import GradeJobs
from lecturepilot.study_api.ingest_wiring import ingestion_service
from lecturepilot.study_api.model_seam import StudyModels, native_models


def register_study_routes(app: FastAPI, models: StudyModels | None = None) -> None:
    models = models or native_models(app.state.model_usage)
    app.state.study = StudyServices(
        layout=app.state.layout, models=models, grades=GradeJobs(models)
    )
    if not hasattr(app.state, "ingestion"):
        app.state.ingestion = ingestion_service(app)
    register_error_handlers(app)
    for module in (
        routes_areas,
        routes_attempts,
        routes_knowledge,
        routes_lessons,
        routes_mocks,
        routes_plan,
        routes_posters,
        routes_progress,
        routes_tutor,
        routes_voice,
        routes_worksheets,
    ):
        app.include_router(module.router)
