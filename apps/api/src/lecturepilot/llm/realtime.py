"""OpenAI Realtime voice calls: server-side SDP exchange and the sideband control socket.

The browser sends its WebRTC SDP offer to our API; we post it with the session config and
the server-held key to `POST /v1/realtime/calls` (the "unified interface"), return the
answer SDP and attach a server WebSocket (`wss://…/v1/realtime?call_id=…`) that receives
every event and runs every tool call. The browser never holds a key, never configures the
session and never sees tool outputs. Docs checked: see docs/voice.md.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

API = "https://api.openai.com/v1/realtime"
SIDEBAND = "wss://api.openai.com/v1/realtime"
MODELS = ("gpt-realtime-2.1", "gpt-realtime-2.1-mini")
DEFAULT_MODEL = MODELS[0]
TRANSCRIBE_MODEL = "gpt-live-transcribe"
KEY_ENV = "OPENAI_API_KEY"
MODEL_ENV = "LECTUREPILOT_VOICE_MODEL"
MAX_SDP = 64_000


class VoiceUnavailable(RuntimeError):
    """Voice cannot start here (missing key or unsupported model). Maps to HTTP 503."""


class RealtimeError(RuntimeError):
    """The provider refused or failed a realtime request. Maps to HTTP 502."""


@dataclass(frozen=True)
class RealtimeSettings:
    model: str
    api_key: str

    @property
    def usage_model(self) -> str:
        return f"openai/{self.model}"


def realtime_settings() -> RealtimeSettings:
    model = os.getenv(MODEL_ENV, "").strip() or DEFAULT_MODEL
    if model not in MODELS:
        raise VoiceUnavailable(f"{MODEL_ENV} must be one of {', '.join(MODELS)} (got {model}).")
    key = os.getenv(KEY_ENV, "").strip()
    if not key:
        raise VoiceUnavailable(
            f"Voice mode needs {KEY_ENV} in .env.local (an OpenAI key with Realtime access). "
            "Add it and restart LecturePilot."
        )
    return RealtimeSettings(model=model, api_key=key)


@dataclass(frozen=True)
class CreatedCall:
    call_id: str
    answer_sdp: str


class Sideband(Protocol):
    async def send(self, event: dict) -> None: ...
    async def recv(self) -> dict | None:
        """The next server event, or None once the socket closed."""
        ...

    async def close(self) -> None: ...


class RealtimeClient(Protocol):
    model: str

    async def create_call(self, offer_sdp: str, session: dict) -> CreatedCall: ...
    async def attach(self, call_id: str) -> Sideband: ...
    async def hangup(self, call_id: str) -> None: ...


def _error_message(response: httpx.Response) -> str:
    try:
        error = response.json().get("error") or {}
        message = str(error.get("message") or "")[:300]
    except (ValueError, AttributeError):
        message = ""
    return f"OpenAI Realtime refused the call ({response.status_code}). {message}".strip()


class _WebSocketSideband:
    def __init__(self, socket) -> None:
        self.socket = socket

    async def send(self, event: dict) -> None:
        await self.socket.send(json.dumps(event, ensure_ascii=False))

    async def recv(self) -> dict | None:
        from websockets.exceptions import ConnectionClosed

        try:
            raw = await self.socket.recv()
        except ConnectionClosed:
            return None
        try:
            event = json.loads(raw)
        except ValueError:
            return {"type": "lecturepilot.invalid_event"}
        return event if isinstance(event, dict) else {"type": "lecturepilot.invalid_event"}

    async def close(self) -> None:
        await self.socket.close()


class OpenAIRealtime:
    """Production client. `http` is injectable so tests can mock the transport."""

    def __init__(self, settings: RealtimeSettings, http: httpx.AsyncClient | None = None):
        self.settings = settings
        self.model = settings.model
        self.http = http

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.settings.api_key}"}

    async def _post(self, url: str, **kwargs: Any) -> httpx.Response:
        if self.http is not None:
            return await self.http.post(url, headers=self._headers(), **kwargs)
        async with httpx.AsyncClient(timeout=20) as http:
            return await http.post(url, headers=self._headers(), **kwargs)

    async def create_call(self, offer_sdp: str, session: dict) -> CreatedCall:
        files = {
            "sdp": (None, offer_sdp, "application/sdp"),
            "session": (None, json.dumps(session, ensure_ascii=False), "application/json"),
        }
        try:
            response = await self._post(f"{API}/calls", files=files)
        except httpx.HTTPError as error:
            raise RealtimeError(
                f"OpenAI Realtime is unreachable: {type(error).__name__}"
            ) from error
        if response.status_code >= 300:
            raise RealtimeError(_error_message(response))
        location = response.headers.get("location", "")
        call_id = location.rstrip("/").rsplit("/", 1)[-1]
        if not call_id.startswith("rtc_") or not response.text.startswith("v="):
            raise RealtimeError("OpenAI Realtime returned no call id or SDP answer.")
        return CreatedCall(call_id=call_id, answer_sdp=response.text)

    async def attach(self, call_id: str) -> Sideband:
        import websockets

        try:
            socket = await websockets.connect(
                f"{SIDEBAND}?call_id={call_id}",
                additional_headers=self._headers(),
                max_size=8 * 1024 * 1024,
                open_timeout=15,
            )
        except (OSError, websockets.exceptions.WebSocketException) as error:
            raise RealtimeError(f"Could not attach to the voice call: {error}") from error
        return _WebSocketSideband(socket)

    async def hangup(self, call_id: str) -> None:
        try:
            await self._post(f"{API}/calls/{call_id}/hangup")
        except httpx.HTTPError:
            pass  # the browser closing its peer connection ends the call as well


def realtime_client() -> OpenAIRealtime:
    return OpenAIRealtime(realtime_settings())
