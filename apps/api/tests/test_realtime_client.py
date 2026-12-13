"""Realtime transport: SDP exchange over a mocked HTTP transport, key checks, usage pricing."""

import httpx
import pytest

from lecturepilot.llm.realtime import OpenAIRealtime, RealtimeError, RealtimeSettings
from lecturepilot.llm.realtime import VoiceUnavailable, realtime_settings
from lecturepilot.llm.realtime_usage import estimate_usd, usage_fields
from voice_support import USAGE


def client_with(handler) -> OpenAIRealtime:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAIRealtime(RealtimeSettings(model="gpt-realtime-2.1", api_key="sk-test"), http)


async def test_create_call_posts_sdp_and_session_with_the_server_key():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = request.content.decode()
        return httpx.Response(
            201, text="v=0\r\nanswer", headers={"Location": "/v1/realtime/calls/rtc_abc123"}
        )

    created = await client_with(handler).create_call("v=0\r\noffer", {"type": "realtime"})
    assert created.call_id == "rtc_abc123" and created.answer_sdp.startswith("v=0")
    assert seen["url"] == "https://api.openai.com/v1/realtime/calls"
    assert seen["auth"] == "Bearer sk-test"
    assert 'name="sdp"' in seen["body"] and 'name="session"' in seen["body"]
    assert '{"type": "realtime"}' in seen["body"] and "v=0\r\noffer" in seen["body"]


async def test_provider_refusals_are_clear_errors():
    def handler(request):
        return httpx.Response(401, json={"error": {"message": "Incorrect API key provided"}})

    with pytest.raises(RealtimeError, match="401.*Incorrect API key"):
        await client_with(handler).create_call("v=0", {})

    def no_location(request):
        return httpx.Response(201, text="v=0")

    with pytest.raises(RealtimeError, match="no call id"):
        await client_with(no_location).create_call("v=0", {})


def test_settings_need_a_key_and_a_current_model(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(VoiceUnavailable, match="OPENAI_API_KEY"):
        realtime_settings()
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert realtime_settings().model == "gpt-realtime-2.1"
    monkeypatch.setenv("LECTUREPILOT_VOICE_MODEL", "gpt-realtime-2.1-mini")
    assert realtime_settings().model == "gpt-realtime-2.1-mini"
    monkeypatch.setenv("LECTUREPILOT_VOICE_MODEL", "gpt-realtime-mini")
    with pytest.raises(VoiceUnavailable):
        realtime_settings()


def test_usage_is_split_by_modality_and_priced_per_model():
    fields = usage_fields(USAGE)
    assert fields["input_audio_tokens"] == 200 and fields["cached_text_tokens"] == 400
    full = estimate_usd("gpt-realtime-2.1", fields)
    mini = estimate_usd("gpt-realtime-2.1-mini", fields)
    assert full == pytest.approx((400 * 4 + 400 * 0.4 + 200 * 32 + 100 * 24 + 400 * 64) / 1e6)
    assert mini < full / 2
    assert usage_fields(None) is None and estimate_usd("unknown", fields) is None
