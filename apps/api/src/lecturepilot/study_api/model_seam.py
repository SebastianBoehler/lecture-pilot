"""The one seam between study orchestration and a model provider.

`StructuredModel.complete(StudyCall)` makes one tool-free call with a native output schema:
stable instructions and item/course context before the prompt-cache boundary, learner text
and images after it. `TutorModel.stream(TutorCall)` streams one tutor turn whose tools come
from the call's toolbox (`specs()`, run server-side by `run()`; see `tutor_tools.py`).
Tests inject fakes; production uses the metered native gateway (every request lands in `model-usage.jsonl`). Provider
settings resolve at call time, so a missing key fails that call clearly.
"""

from __future__ import annotations

import json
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
    """Page tools only (tests and minimal callers). The study tutor passes the full
    `tutor_tools.TutorToolbox`, which has the same `specs()`/`run()` surface."""

    read_page: Callable[[str, int], str]
    search: Callable[[str], list[dict]]
    activity: list[dict] = field(default_factory=list)

    def specs(self) -> list[dict]:
        from lecturepilot.study_api.tutor_specs import PAGE_TOOLS, SPECS

        return [SPECS[name] for name in PAGE_TOOLS]

    def run(self, name: str, arguments: dict) -> str:
        if name == "read_page":
            return self.read_page(str(arguments["material_digest"]), int(arguments["page"]))
        return json.dumps(self.search(str(arguments["query"])), ensure_ascii=False)


@dataclass(frozen=True)
class TutorCall:
    """Request order: instructions, `context` (shared by every learner of this problem or
    topic), the cache boundary, then the history, `private_context` (this learner's answer
    and grade) and the message."""

    instructions: str
    context: str
    history: list[tuple[str, str]]  # (role: user|assistant, text)
    message: str
    tools: Any  # TutorTools or tutor_tools.TutorToolbox: specs() and run(name, arguments)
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
    """The tier's provider settings and reasoning effort (`providers.ROUTES`)."""
    from lecturepilot.core.models import ProviderCapability
    from lecturepilot.llm.providers import ProviderRegistry, workload_effort, workload_settings

    settings = ProviderRegistry.from_env().require_ready(
        [ProviderCapability.CHAT, ProviderCapability.STRUCTURED_JSON]
    )
    effort = workload_effort(settings, tier)
    return (workload_settings(settings, tier) if tier else settings), effort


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
    effort: str | None = None  # pinned with `settings` (benchmarks); else the call's tier

    async def complete(self, call: StudyCall) -> StudyReply:
        from pydantic_ai import Agent, BinaryContent, CachePoint, ModelRetry, NativeOutput
        from pydantic_ai import StructuredDict

        from lecturepilot.llm.native_model_settings import native_model_settings

        settings, effort = (self.settings, self.effort) if self.settings else _settings(call.tier)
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
                    settings,
                    temperature=0.0,
                    reasoning_effort=effort or "low",
                    max_tokens=call.max_tokens,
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

        settings = self.settings or _settings(None)[0]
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
                tools=[_tool(tools, spec) for spec in tools.specs()],
                model_settings=native_model_settings(
                    settings, temperature=0.3, reasoning_effort="low", max_tokens=4_000
                ),
            )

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


def public_error(exc: Exception) -> str:
    """A fixed, learner-safe message for a failed model call: never a raw provider body."""
    import httpx
    from openai import APIError
    from pydantic_ai.exceptions import ModelAPIError

    from lecturepilot.llm.model_client import ModelExecutionError
    from lecturepilot.llm.model_provider_errors import model_provider_error_message

    if isinstance(exc, ModelExecutionError):
        return str(exc)[:300]
    if isinstance(exc, (APIError, ModelAPIError, httpx.HTTPError, TimeoutError)):
        try:
            provider = _settings(None)[0].provider
        except Exception:  # no ready provider: name it generically
            provider = "model"
        return model_provider_error_message(exc, provider=provider)
    return "The tutor could not answer. Try again."


def _tool(tools, spec: dict):
    from pydantic_ai import Tool

    def run(**arguments) -> str:  # sync: pydantic-ai runs it in a worker thread
        return tools.run(spec["name"], arguments)

    return Tool.from_schema(run, spec["name"], spec["description"], spec["parameters"])


def native_models(recorder) -> StudyModels:
    return StudyModels(structured=NativeStructuredModel(recorder), tutor=NativeTutorModel(recorder))
