"""Study error mapping: 409 conflicts that carry a link target (`attempt_id`, `mock_id`) next
to `detail`, invalid ids as 404, and model failures on study routes as 502 (provider failed)
or 503 (no provider configured) with the provider's message."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from lecturepilot.llm.model_client import ModelExecutionError
from lecturepilot.llm.providers import ProviderConfigurationError
from lecturepilot.study_api.paths import BadId


class Conflict(HTTPException):
    def __init__(self, detail: str, **extra: object) -> None:
        super().__init__(409, detail)
        self.extra = extra


def _study_path(request: Request) -> bool:
    return "/study" in request.url.path


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(Conflict)
    async def conflict(request: Request, exc: Conflict):
        return JSONResponse({"detail": exc.detail, **exc.extra}, status_code=409)

    @app.exception_handler(BadId)
    async def bad_id(request: Request, exc: BadId):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(ModelExecutionError)
    async def model_failed(request: Request, exc: ModelExecutionError):
        if not _study_path(request):
            raise exc
        return JSONResponse({"detail": f"The model call failed: {exc}"}, status_code=502)

    @app.exception_handler(ProviderConfigurationError)
    async def not_configured(request: Request, exc: ProviderConfigurationError):
        if not _study_path(request):
            raise exc
        return JSONResponse({"detail": str(exc)}, status_code=503)
