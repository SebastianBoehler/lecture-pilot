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


SENTINEL = "sk-proj-SENTINEL-9f3a"


async def test_provider_errors_never_echo_provider_text(caplog):
    def handler(request):
        message = f"Incorrect API key provided: {SENTINEL}"
        return httpx.Response(401, json={"error": {"message": message}})

    with pytest.raises(RealtimeError) as refused:
        await client_with(handler).create_call("v=0", {})
    assert str(refused.value) == "The OpenAI key was refused. Check it on the server."
    assert refused.value.status == 401
    assert SENTINEL not in caplog.text and "401" in caplog.text

    def no_credits(request):
        error = {"type": "insufficient_quota", "code": "insufficient_quota", "message": SENTINEL}
        return httpx.Response(429, json={"error": error})

    with pytest.raises(RealtimeError, match="credits are exhausted") as broke:
        await client_with(no_credits).create_call("v=0", {})
    assert SENTINEL not in str(broke.value)

    def no_location(request):
        return httpx.Response(201, text="v=0")

    with pytest.raises(RealtimeError, match="no usable answer"):
        await client_with(no_location).create_call("v=0", {})


async def test_hangup_reports_whether_the_provider_confirmed():
    codes = iter([500, 404, 200])

    def handler(request):
        return httpx.Response(next(codes))

    client = client_with(handler)
    with pytest.raises(RealtimeError, match="hang-up"):
        await client.hangup("rtc_x")
    await client.hangup("rtc_x")  # 404: already gone
    await client.hangup("rtc_x")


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
