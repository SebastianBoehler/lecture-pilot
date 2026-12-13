"""The one seam between study orchestration and a model provider.

`StructuredModel.complete(StudyCall)` makes one tool-free call with a native output schema:
stable instructions and item/course context before the prompt-cache boundary, learner text
and images after it. `TutorModel.stream(TutorCall)` streams one tutor turn whose only tools
are the typed, visibility-checked page tools in `TutorTools`. Tests inject fakes; production
uses the metered native gateway (every request lands in `model-usage.jsonl`). Provider
settings resolve at call time, so a missing key fails that call clearly.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class StudyCall:
    stage: str
    instructions: str
    context: str
    prompt: str
    schema: dict
    images: tuple[tuple[bytes, str], ...] = ()
    validate: Callable[[dict], dict] | None = None
    max_tokens: int = 8_000
    tier: str | None = None

    def texts(self) -> tuple[str, ...]:
        return (self.instructions, self.context, self.prompt)


@dataclass
class StudyReply:
    output: dict
    model: str


class StructuredModel(Protocol):
    async def complete(self, call: StudyCall) -> StudyReply: ...


@dataclass
class TutorTools:
    """Typed tools over visible course pages. Each call is reported as an activity event."""

    read_page: Callable[[str, int], str]
    search: Callable[[str], list[dict]]
    activity: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class TutorCall:
    """Request order: instructions, `context` (shared by every learner of this problem or
    topic), the cache boundary, then the history, `private_context` (this learner's answer
    and grade) and the message."""

    instructions: str
    context: str
    history: list[tuple[str, str]]  # (role: user|assistant, text)
    message: str
    tools: TutorTools
    private_context: str = ""


class TutorModel(Protocol):
    def stream(self, call: TutorCall) -> AsyncIterator[dict]:
        """Yield {"type": "delta", "text"} and {"type": "activity", ...}; end with
        {"type": "final", "text"}."""
        ...


@dataclass
class StudyModels:
    structured: StructuredModel
    tutor: TutorModel


def _settings(tier: str | None):
    from lecturepilot.core.models import ProviderCapability
    from lecturepilot.llm.providers import ProviderRegistry, workload_settings

    settings = ProviderRegistry.from_env().require_ready(
        [ProviderCapability.CHAT, ProviderCapability.STRUCTURED_JSON]
    )
    return workload_settings(settings, tier) if tier else settings


@asynccontextmanager
async def _gateway(settings, recorder, stage: str, injected=None):
    from lecturepilot.llm.native_provider import MeteredModel, native_model

    if injected is not None:  # transport tests: a pydantic-ai test model, still metered
        yield MeteredModel(injected, settings, recorder, stage=stage)
        return
    async with native_model(settings, recorder, stage=stage) as model:
        yield model


@dataclass
class NativeStructuredModel:
    recorder: Any
    model: Any = None  # injected pydantic-ai model for transport tests
    settings: Any = None

    async def complete(self, call: StudyCall) -> StudyReply:
        from pydantic_ai import Agent, BinaryContent, CachePoint, ModelRetry, NativeOutput
        from pydantic_ai import StructuredDict

        from lecturepilot.llm.native_model_settings import native_model_settings

        settings = self.settings or _settings(call.tier)
        content: list = []
        if call.context:
            content += [call.context, CachePoint()]
        content.append(call.prompt)
        content += [BinaryContent(data=data, media_type=media) for data, media in call.images]
        async with _gateway(settings, self.recorder, call.stage, self.model) as model:
            agent = Agent(
                model,
                output_type=NativeOutput(StructuredDict(call.schema), strict=True),
                instructions=call.instructions,
                retries=2,
                model_settings=native_model_settings(
                    settings, temperature=0.0, reasoning_effort="low", max_tokens=call.max_tokens
                ),
            )
            if call.validate is not None:
                check = call.validate

                @agent.output_validator
                def _validate(ctx, output):
                    try:
                        return check(output)
                    except ValueError as exc:
                        raise ModelRetry(str(exc)) from exc

            result = await _run(agent, content, call.stage, settings)
        return StudyReply(output=result.output, model=settings.model)


async def _run(agent, content, stage: str, settings):
    import httpx
    from openai import APIError
    from pydantic_ai.exceptions import ModelAPIError, UnexpectedModelBehavior

    from lecturepilot.llm.model_client import ModelExecutionError
    from lecturepilot.llm.model_provider_errors import model_provider_error_message

    try:
        return await agent.run(content)
    except UnexpectedModelBehavior as exc:
        raise ModelExecutionError(f"{stage} returned invalid output: {exc}") from exc
    except (APIError, ModelAPIError, httpx.HTTPError, TimeoutError) as exc:
        raise ModelExecutionError(
            model_provider_error_message(exc, provider=settings.provider)
        ) from exc


@dataclass
class NativeTutorModel:
    recorder: Any
    model: Any = None
    settings: Any = None

    async def stream(self, call: TutorCall) -> AsyncIterator[dict]:
        from pydantic_ai import Agent, CachePoint
        from pydantic_ai.messages import (
            FunctionToolCallEvent,
            ModelRequest,
            ModelResponse,
            PartDeltaEvent,
            PartStartEvent,
            TextPart,
            TextPartDelta,
            UserPromptPart,
        )
        from pydantic_ai.run import AgentRunResultEvent

        from lecturepilot.llm.native_model_settings import native_model_settings

        settings = self.settings or _settings(None)
        tools = call.tools
        stable: list = [call.context, CachePoint()] if call.context else []
        history = []
        for role, text in call.history:
            if role == "user":
                content = [*stable, text] if not history else text  # shared context first
                history.append(ModelRequest(parts=[UserPromptPart(content=content)]))
            else:
                history.append(ModelResponse(parts=[TextPart(content=text)]))
        async with _gateway(settings, self.recorder, "study.tutor", self.model) as model:
            agent = Agent(
                model,
                instructions=call.instructions,
                model_settings=native_model_settings(
                    settings, temperature=0.3, reasoning_effort="low", max_tokens=4_000
                ),
            )

            @agent.tool_plain
            def read_page(material_digest: str, page: int) -> str:
                """Read one page of an open course file (by digest and 1-based page)."""
                return tools.read_page(material_digest, page)

            @agent.tool_plain
            def search_pages(query: str) -> list[dict]:
                """Search open course pages; returns digests, pages and short excerpts."""
                return tools.search(query)

            private = [call.private_context] if call.private_context else []
            prompt = [*([] if history else stable), *private, call.message]
            text = ""
            run = agent.run_stream_events(prompt, message_history=history)
            async with run as events:
                async for event in events:
                    if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
                        if event.part.content:
                            yield {"type": "delta", "text": event.part.content}
                    elif isinstance(event, PartDeltaEvent) and isinstance(
                        event.delta, TextPartDelta
                    ):
                        yield {"type": "delta", "text": event.delta.content_delta}
                    elif isinstance(event, FunctionToolCallEvent):
                        yield {"type": "activity", "tool": event.part.tool_name}
                    elif isinstance(event, AgentRunResultEvent):
                        text = str(event.result.output)
            yield {"type": "final", "text": text}


def native_models(recorder) -> StudyModels:
    return StudyModels(structured=NativeStructuredModel(recorder), tutor=NativeTutorModel(recorder))
