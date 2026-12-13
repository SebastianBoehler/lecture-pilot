from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
import os

from httpx2 import AsyncClient, HTTPError, Response
from anthropic import AsyncAnthropic, APIError as AnthropicAPIError
from openai import APIError, AsyncOpenAI
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.models.openai import OpenAIResponsesModel
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.providers.openrouter import OpenRouterProvider

from lecturepilot.llm.model_client import ModelExecutionError
from lecturepilot.llm.model_budget import current_model_budget
from lecturepilot.llm.model_provider_errors import model_provider_error_message
from lecturepilot.llm.model_request_options import NATIVE_REQUEST_TIMEOUT_SECONDS
from lecturepilot.llm.model_usage import ModelUsageRecorder, complete_with_usage, model_attempt
from lecturepilot.llm.model_usage_total import provider_usage_pair
from lecturepilot.core.models import ProviderSettings
from lecturepilot.llm.providers import ProviderConfigurationError


class MeteredModel(WrapperModel):
    """Keep application-wide provider budgets, retries and usage accounting."""

    def __init__(self, model, settings, recorder, response_usage=None, stage="completion"):
        super().__init__(model)
        self.provider_settings, self.recorder = settings, recorder
        self.response_usage = response_usage
        self.stage = stage

    @asynccontextmanager
    async def request_stream(
        self, messages, model_settings, model_request_parameters, run_context=None
    ):
        budget = current_model_budget()
        async with model_attempt(
            self.recorder,
            self.provider_settings.model,
            self.stage,
            before_request=budget.reserve_request if budget else None,
        ) as attempt:
            async with self.wrapped.request_stream(
                messages, model_settings, model_request_parameters, run_context
            ) as stream:
                yield stream
                response = stream.get()
                if response.state == "complete":
                    attempt["response_envelope"] = _envelope(response)
        if budget and attempt:
            budget.record_tokens(response.usage)

    async def request(self, messages, model_settings, model_request_parameters):
        def before_request():
            budget = current_model_budget()
            if budget is not None:
                budget.reserve_request()

        async def invoke(**kwargs):
            if self.response_usage is not None:
                self.response_usage.set(None)
            response = await self.wrapped.request(
                messages, model_settings, model_request_parameters
            )
            usage = response.usage
            if self.response_usage is not None:
                raw = self.response_usage.get()
                counts = provider_usage_pair(raw)
                if counts is None:
                    raise ModelExecutionError(
                        "Provider response omitted usage accounting or returned invalid counters."
                    )
                usage.input_tokens, usage.output_tokens = counts
                input_details = (
                    raw.get("input_tokens_details", raw.get("prompt_tokens_details")) or {}
                )
                usage.cache_read_tokens = input_details.get("cached_tokens", 0)
                if isinstance(input_details.get("cache_write_tokens"), int):
                    usage.cache_write_tokens = input_details["cache_write_tokens"]
                usage.details["reasoning_tokens"] = (
                    raw.get("output_tokens_details", raw.get("completion_tokens_details")) or {}
                ).get("reasoning_tokens", 0)
            return _envelope(response)

        try:
            envelope = await complete_with_usage(
                self.recorder,
                invoke,
                usage_stage=self.stage,
                model=self.provider_settings.model,
                timeout=NATIVE_REQUEST_TIMEOUT_SECONDS,
                before_request=before_request,
            )
        except (ModelAPIError, APIError, AnthropicAPIError, HTTPError, TimeoutError) as exc:
            raise ModelExecutionError(
                model_provider_error_message(
                    exc,
                    provider=self.provider_settings.provider,
                )
            ) from exc
        budget = current_model_budget()
        if budget is not None:
            budget.record_tokens(envelope["response"].usage)
        return envelope["response"]


def _envelope(response):
    usage = response.usage
    return {
        "response": response,
        "usage": {
            "prompt_tokens": usage.input_tokens,
            "completion_tokens": usage.output_tokens,
            "prompt_tokens_details": {
                "cached_tokens": usage.cache_read_tokens,
                "cache_write_tokens": usage.cache_write_tokens,
                "cache_write_1h_tokens": usage.cache_write_1h_tokens,
            },
            "completion_tokens_details": {
                "reasoning_tokens": usage.details.get("reasoning_tokens", 0)
            },
        },
    }


@asynccontextmanager
async def native_model(
    settings: ProviderSettings,
    recorder: ModelUsageRecorder | None,
    *,
    stage: str,
) -> AsyncIterator[MeteredModel]:
    model_id = settings.model.partition("/")[2]
    api_key = os.environ.get(settings.api_key_env)
    if not api_key:
        raise ProviderConfigurationError(f"{settings.api_key_env} is required.")
    response_usage: ContextVar[dict | None] = ContextVar("native_provider_usage", default=None)

    async def observe_response(response: Response):
        from lecturepilot.llm.model_rate_limits import observe_provider_response

        observe_provider_response(settings.model, response)
        if response.is_success and "text/event-stream" not in response.headers.get(
            "content-type", ""
        ):
            await response.aread()
            response_usage.set(response.json().get("usage"))

    if settings.provider in {"openai", "openrouter"}:
        base_url = (
            "https://openrouter.ai/api/v1"
            if settings.provider == "openrouter"
            else os.environ.get("OPENAI_BASE_URL")
        )
        async with AsyncClient(event_hooks={"response": [observe_response]}) as http_client:
            async with AsyncOpenAI(
                api_key=api_key, base_url=base_url, max_retries=0, http_client=http_client
            ) as client:
                model = (
                    OpenAIResponsesModel(model_id, provider=OpenAIProvider(openai_client=client))
                    if settings.provider == "openai"
                    # OpenRouterModel maps CachePoint and openrouter_cache_* settings to cache_control.
                    else OpenRouterModel(
                        model_id, provider=OpenRouterProvider(openai_client=client)
                    )
                )
                yield MeteredModel(model, settings, recorder, response_usage, stage)
    elif settings.provider == "anthropic":
        async with AsyncAnthropic(api_key=api_key, max_retries=0) as client:
            model = AnthropicModel(model_id, provider=AnthropicProvider(anthropic_client=client))
            yield MeteredModel(model, settings, recorder, stage=stage)
    elif settings.provider in {"google", "gemini"}:
        from google import genai
        from google.genai.types import HttpOptions, HttpRetryOptions
        from pydantic_ai.models.google import GoogleModel
        from pydantic_ai.providers.google import GoogleProvider

        client = genai.Client(
            api_key=api_key,
            http_options=HttpOptions(
                timeout=NATIVE_REQUEST_TIMEOUT_SECONDS * 1000,
                retry_options=HttpRetryOptions(attempts=1),
            ),
        )
        try:
            model = GoogleModel(model_id, provider=GoogleProvider(client=client))
            yield MeteredModel(model, settings, recorder, None, stage)
        finally:
            await client.aio.aclose()
            client.close()
    else:
        raise ProviderConfigurationError("Unsupported model provider.")
