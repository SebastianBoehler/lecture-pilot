"""Production wiring of the ingestion service: provider settings resolve per call, so a missing
key fails the build with a clear message instead of leaving it stuck in `running`."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import FastAPI

from lecturepilot.study.ingest.model_client import ModelReply, ModelRequest, NativeIngestModel
from lecturepilot.study.ingest.service import IngestionService


@dataclass
class LazyIngestModel:
    recorder: object

    async def complete(self, request: ModelRequest) -> ModelReply:
        from lecturepilot.core.models import ProviderCapability
        from lecturepilot.llm.providers import ProviderRegistry

        settings = ProviderRegistry.from_env().require_ready(
            [ProviderCapability.CHAT, ProviderCapability.STRUCTURED_JSON]
        )
        return await NativeIngestModel(settings, self.recorder).complete(request)


def ingestion_service(app: FastAPI) -> IngestionService:
    model = LazyIngestModel(app.state.model_usage)
    return IngestionService(app.state.layout, lambda: model, app=app)
