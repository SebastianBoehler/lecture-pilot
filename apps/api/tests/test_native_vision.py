from functools import partial
import json

import httpx2
import pytest
from anthropic import AsyncAnthropic
from pydantic_ai import Agent

from lecturepilot.llm.model_usage import ModelUsageRecorder
from lecturepilot.llm.native_completion import native_completion
from lecturepilot.llm.native_model_settings import native_model_settings
from lecturepilot.llm.native_prompt import page_image
from lecturepilot.llm.native_provider import native_model
from lecturepilot.llm.providers import ProviderRegistry, workload_settings


def anthropic_settings(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    return ProviderRegistry("anthropic/claude-sonnet-5-5").require_ready([])


def test_anthropic_tiers_and_sampling(monkeypatch):
    settings = anthropic_settings(monkeypatch)
    assert workload_settings(settings, "utility").model == "anthropic/claude-haiku-5-5"
    for tier in ("review", "authoring"):
        assert workload_settings(settings, tier).model == "anthropic/claude-opus-5-5"
    for model in ("openai/o3", "openrouter/anthropic/claude-opus-5-5", settings.model):
        options = native_model_settings(
            settings.model_copy(update={"provider": model.split("/")[0], "model": model}),
            tool_calls=True,
        )
        assert "temperature" not in options


async def complete(settings, recorder):
    return await native_completion(
        settings=settings,
        stage="items",
        recorder=recorder,
        messages=[
            {"role": "system", "content": "Extract items."},
            {"role": "user", "content": "Lesson", "cache_boundary": True},
            {"role": "user", "content": ["Read this", page_image(b"page")]},
        ],
        response_format={
            "json_schema": {
                "schema": {
                    "type": "object",
                    "properties": {"number": {"type": "integer"}},
                    "required": ["number"],
                    "additionalProperties": False,
                }
            }
        },
    )


async def test_anthropic_native_format_and_cache_boundary(tmp_path, monkeypatch):
    def respond(request):
        body = json.loads(request.content)
        assert body["model"] == "claude-sonnet-5-5"
        assert not {"temperature", "tools", "tool_choice"} & body.keys()
        assert body["output_config"]["format"]["type"] == "json_schema"
        assert body["output_config"]["effort"] == "low"
        assert body["system"][0]["cache_control"]["ttl"] == "1h"
        lesson, question, image = body["messages"][0]["content"]
        assert lesson["text"] == "Lesson" and lesson["cache_control"]["ttl"] == "1h"
        assert "cache_control" not in question and "cache_control" not in image
        assert image["source"] == {"type": "base64", "media_type": "image/png", "data": "cGFnZQ=="}
        return httpx2.Response(
            200,
            json={
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "model": body["model"],
                "content": [{"type": "text", "text": '{"number":1}'}],
                "stop_reason": "end_turn",
                "usage": {
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "cache_read_input_tokens": 40,
                    "cache_creation_input_tokens": 20,
                    "cache_creation": {
                        "ephemeral_1h_input_tokens": 20,
                        "ephemeral_5m_input_tokens": 0,
                    },
                },
            },
        )

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(respond), timeout=120)
    monkeypatch.setattr(
        "lecturepilot.llm.native_provider.AsyncAnthropic",
        partial(AsyncAnthropic, http_client=client),
    )
    recorder = ModelUsageRecorder(tmp_path)
    assert await complete(anthropic_settings(monkeypatch), recorder) == {"number": 1}
    row = json.loads(recorder.path.read_text())
    assert row["cache_write_1h_tokens"] == 20
    assert row["estimated_cost_usd"] == pytest.approx(0.000154)
    assert (row["input_tokens"], row["cached_input_tokens"], row["cache_write_input_tokens"]) == (
        70,
        40,
        20,
    )


@pytest.mark.parametrize("provider", ["openai", "gemini"])
async def test_native_image_transport(provider, monkeypatch, tmp_path):
    def respond(request):
        body = json.loads(request.content)
        if provider == "openai":
            assert body["input"][-1]["content"][-1]["image_url"] == "data:image/png;base64,cGFnZQ=="
            return httpx2.Response(
                200,
                json={
                    "id": "resp_test",
                    "object": "response",
                    "created_at": 1,
                    "model": "gpt-4.1",
                    "status": "completed",
                    "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
                    "output": [
                        {
                            "type": "message",
                            "id": "msg_test",
                            "role": "assistant",
                            "status": "completed",
                            "content": [
                                {"type": "output_text", "text": '{"number":1}', "annotations": []}
                            ],
                        }
                    ],
                },
            )
        assert body["contents"][-1]["parts"][-1]["inlineData"]["data"] == "cGFnZQ=="
        return httpx2.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"role": "model", "parts": [{"text": '{"number":1}'}]},
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 10,
                    "candidatesTokenCount": 5,
                    "totalTokenCount": 15,
                },
            },
        )

    transport = httpx2.MockTransport(respond)
    if provider == "openai":
        monkeypatch.setenv("OPENAI_API_KEY", "fake")
        model_id = "gpt-4.1"
        monkeypatch.setattr(
            "lecturepilot.llm.native_provider.AsyncClient",
            partial(httpx2.AsyncClient, transport=transport),
        )
    else:
        from google import genai

        monkeypatch.setenv("GEMINI_API_KEY", "fake")
        model_id = "gemini-3.1-flash-lite"
        create_client = genai.Client

        def local_client(*, api_key, http_options):
            http_options.httpx_async_client = httpx2.AsyncClient(transport=transport, timeout=120)
            return create_client(api_key=api_key, http_options=http_options)

        monkeypatch.setattr(genai, "Client", local_client)
    settings = ProviderRegistry(f"{provider}/{model_id}").require_ready([])
    recorder = ModelUsageRecorder(tmp_path)
    assert await complete(settings, recorder) == {"number": 1}
    assert json.loads(recorder.path.read_text())["total_tokens"] == 15


async def test_anthropic_stream_preserves_deltas_and_usage(monkeypatch, tmp_path):
    settings = anthropic_settings(monkeypatch)

    def respond(request):
        assert json.loads(request.content)["stream"]
        events = [
            {
                "type": "message_start",
                "message": {
                    "type": "message",
                    "id": "msg_test",
                    "role": "assistant",
                    "model": "claude-sonnet-5-5",
                    "content": [],
                    "usage": {"input_tokens": 10, "output_tokens": 0},
                },
            },
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
            *[
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": text},
                }
                for text in ("One", " two")
            ],
            {"type": "content_block_stop", "index": 0},
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn"},
                "usage": {"output_tokens": 2},
            },
            {"type": "message_stop"},
        ]
        return httpx2.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text="".join(
                f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events
            ),
        )

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(respond), timeout=120)
    monkeypatch.setattr(
        "lecturepilot.llm.native_provider.AsyncAnthropic",
        partial(AsyncAnthropic, http_client=client),
    )
    recorder = ModelUsageRecorder(tmp_path)
    async with native_model(settings, recorder, stage="tutor") as model:
        async with Agent(model).run_stream("Count") as stream:
            assert (
                "".join([piece async for piece in stream.stream_text(delta=True, debounce_by=None)])
                == "One two"
            )
    assert json.loads(recorder.path.read_text())["total_tokens"] == 12
