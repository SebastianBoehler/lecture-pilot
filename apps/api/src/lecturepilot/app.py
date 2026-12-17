from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Response
from fastapi.concurrency import run_in_threadpool

from lecturepilot.courses.course_routes import register_course_routes
from lecturepilot.core.body_limits import RequestBodyLimitMiddleware
from lecturepilot.core.local_guard import LocalGuard, allowed_hosts
from lecturepilot.core.local_workspace import initialize_workspace, readiness, workspace_root
from lecturepilot.core.security_headers import SecurityHeadersMiddleware
from lecturepilot.core.speech import register_speech_routes
from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.learner.learner_profile_routes import register_learner_profile_routes
from lecturepilot.learner.user_memory import UserMemoryStore
from lecturepilot.llm.model_usage import ModelUsageRecorder
from lecturepilot.llm.usage_report import UsageReport, bind_usage_course, usage_report
from lecturepilot.runtime_env import load_project_env
from lecturepilot.study_api.routes import register_study_routes


def create_app() -> FastAPI:
    load_project_env()
    root = workspace_root()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await run_in_threadpool(initialize_workspace, root)
        try:
            yield
        finally:
            await app.state.study.voice.end_all("shutdown")

    app = FastAPI(
        title="LecturePilot API",
        lifespan=lifespan,
        openapi_url=None,
        dependencies=[Depends(bind_usage_course)],
    )
    app.state.layout = StorageLayout(root)
    app.state.model_usage = ModelUsageRecorder(root)
    app.state.user_memory_store = UserMemoryStore(app.state.layout)
    app.add_middleware(RequestBodyLimitMiddleware)
    app.add_middleware(LocalGuard, allowed=allowed_hosts())
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready(response: Response) -> dict[str, object]:
        checks = readiness(root)
        if not all(checks.values()):
            response.status_code = 503
        return {"status": "ok" if all(checks.values()) else "error", "checks": checks}

    @app.get("/usage")
    def usage() -> UsageReport:
        return usage_report(app.state.model_usage.path)

    register_speech_routes(app)
    register_course_routes(app)
    register_learner_profile_routes(app)
    register_study_routes(app)
    return app


app = create_app()
