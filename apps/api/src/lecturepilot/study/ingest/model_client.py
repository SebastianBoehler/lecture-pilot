"""The one seam between ingestion steps and a model provider.

Every step builds a `ModelRequest`: stable instructions and course excerpts (before the
prompt-cache boundary), then call-specific text and page images. No tools are ever offered.
Tests substitute a fake `IngestModel`; production uses `NativeIngestModel`, which goes through
the shared metered gateway so every provider attempt lands in the usage log.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from lecturepilot.llm.model_client import ModelExecutionError

MAX_RETRY_TOKENS = 32_000


@dataclass(frozen=True)
class PageImage:
    label: str
    png: bytes


@dataclass(frozen=True)
class ModelRequest:
    step: str
    instructions: str
    context: str
    prompt: str
    schema: dict
    images: tuple[PageImage, ...] = ()
    validate: Callable[[dict], dict] | None = None
    max_tokens: int = 16_000
    tier: str | None = None

    def texts(self) -> tuple[str, ...]:
        return (self.instructions, self.context, self.prompt, *(i.label for i in self.images))


@dataclass
class ModelReply:
    output: dict
    input_tokens: int | None = None
    output_tokens: int | None = None


class IngestModel(Protocol):
    async def complete(self, request: ModelRequest) -> ModelReply: ...


@dataclass
class NativeIngestModel:
    """Structured, tool-free calls with native output schemas and page images."""

    settings: object
    recorder: object | None = None
    model: object | None = None  # injected pydantic-ai model for transport tests

    async def complete(self, request: ModelRequest) -> ModelReply:
        from contextlib import asynccontextmanager

        import httpx
        from openai import APIError
        from pydantic_ai import Agent, BinaryContent, CachePoint, ModelRetry, NativeOutput
        from pydantic_ai import StructuredDict
        from pydantic_ai.exceptions import (
            ModelAPIError,
            OutputTokenLimitExceeded,
            UnexpectedModelBehavior,
        )

        from lecturepilot.core.local_workspace import workspace_root
        from lecturepilot.llm.model_provider_errors import model_provider_error_message
        from lecturepilot.llm.model_usage import ModelUsageRecorder
        from lecturepilot.llm.native_model_settings import native_model_settings
        from lecturepilot.llm.native_provider import MeteredModel, native_model
        from lecturepilot.llm.providers import ProviderConfigurationError, workload_effort
        from lecturepilot.llm.providers import workload_settings

        settings = self.settings
        effort = workload_effort(settings, request.tier)
        if request.tier is not None:
            settings = workload_settings(settings, request.tier)
        stage = f"ingest.{request.step}"
        recorder = self.recorder or ModelUsageRecorder(workspace_root())

        @asynccontextmanager
        async def gateway():
            if self.model is not None:
                yield MeteredModel(self.model, settings, recorder, stage=stage)
            else:
                async with native_model(settings, recorder, stage=stage) as model:
                    yield model

        content: list = []
        if request.context:
            content += [request.context, CachePoint()]
        content.append(request.prompt)
        for image in request.images:
            content += [image.label, BinaryContent(data=image.png, media_type="image/png")]
        result = None
        budgets = (request.max_tokens, min(request.max_tokens * 4, MAX_RETRY_TOKENS))
        for attempt, budget in enumerate(budgets):
            async with gateway() as model:
                agent = Agent(
                    model,
                    output_type=NativeOutput(StructuredDict(request.schema), strict=True),
                    instructions=request.instructions,
                    retries=2,
                    model_settings=native_model_settings(
                        settings, temperature=0.0, reasoning_effort=effort, max_tokens=budget
                    ),
                )
                if request.validate is not None:
                    check = request.validate

                    @agent.output_validator
                    def _validate(ctx, output):
                        try:
                            return check(output)
                        except ValueError as exc:
                            raise ModelRetry(str(exc)) from exc

                try:
                    result = await agent.run(content)
                    break
                except OutputTokenLimitExceeded as exc:
                    # A cut-off answer needs room, not a re-prompt: retry once with a larger budget.
                    if attempt + 1 < len(budgets) and budgets[1] > budget:
                        continue
                    raise ModelExecutionError(
                        f"{stage} hit the output token limit ({budget}): {exc}"
                    ) from exc
                except UnexpectedModelBehavior as exc:
                    raise ModelExecutionError(f"{stage} returned invalid output: {exc}") from exc
                except (ModelExecutionError, ProviderConfigurationError):
                    raise
                except (APIError, ModelAPIError, httpx.HTTPError, TimeoutError) as exc:
                    raise ModelExecutionError(
                        model_provider_error_message(exc, provider=settings.provider)
                    ) from exc
        assert result is not None
        usage = result.usage
        return ModelReply(
            output=result.output,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
        )
