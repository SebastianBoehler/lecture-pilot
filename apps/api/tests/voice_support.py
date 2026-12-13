"""A fake Realtime client and sideband for voice tests, driven through the app's event loop."""

from __future__ import annotations

import asyncio
import json

from lecturepilot.llm.realtime import CreatedCall

OFFER = "v=0\r\no=- 1 2 IN IP4 127.0.0.1\r\ns=-\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\n"
ANSWER = "v=0\r\no=answer\r\n"


class FakeSideband:
    def __init__(self) -> None:
        self.queue: asyncio.Queue = asyncio.Queue()
        self.sent: list[dict] = []
        self.closed = False

    async def send(self, event: dict) -> None:
        self.sent.append(event)

    async def recv(self) -> dict | None:
        return await self.queue.get()

    async def close(self) -> None:
        self.closed = True
        self.queue.put_nowait(None)

    async def feed(self, *events: dict) -> None:
        for event in events:
            self.queue.put_nowait(event)
        for _ in range(20):  # let the reader and its tasks run
            await asyncio.sleep(0.01)

    def types(self) -> list[str]:
        return [e["type"] for e in self.sent]

    def outputs(self) -> list[dict]:
        found = []
        for e in self.sent:
            if (
                e["type"] == "conversation.item.create"
                and e["item"]["type"] == "function_call_output"
            ):
                text = e["item"]["output"]
                found.append(json.loads(text) if text.startswith("{") else {"text": text})
        return found


class FakeRealtime:
    model = "gpt-realtime-2.1"

    def __init__(self) -> None:
        self.created: list[tuple[str, dict]] = []
        self.hung_up: list[str] = []
        self.sidebands: list[FakeSideband] = []

    async def create_call(self, offer_sdp: str, session: dict) -> CreatedCall:
        self.created.append((offer_sdp, session))
        return CreatedCall(call_id=f"rtc_test{len(self.created)}", answer_sdp=ANSWER)

    async def attach(self, call_id: str) -> FakeSideband:
        sideband = FakeSideband()
        self.sidebands.append(sideband)
        return sideband

    async def hangup(self, call_id: str) -> None:
        self.hung_up.append(call_id)

    @property
    def session(self) -> dict:
        return self.created[-1][1]

    @property
    def sideband(self) -> FakeSideband:
        return self.sidebands[-1]


def use_realtime(client) -> FakeRealtime:
    fake = FakeRealtime()
    client.app.state.study.realtime = lambda: fake
    return fake


def voice_url(course_id: str, tail: str = "") -> str:
    return f"/courses/{course_id}/study/voice" + (f"/{tail}" if tail else "")


def open_call(client, course_id: str, **body) -> dict:
    response = client.post(voice_url(course_id, "calls"), json={"sdp": OFFER, **body})
    assert response.status_code == 201, response.text
    return response.json()


def feed(client, fake: FakeRealtime, *events: dict) -> None:
    client.portal.call(fake.sideband.feed, *events)


def call_of(client, voice_id: str):
    return client.app.state.study.voice.calls[voice_id]


def published(client, voice_id: str, kind: str) -> list[dict]:
    return [e for e in call_of(client, voice_id)._events if e["type"] == kind]


def tool_call(name: str, arguments: dict, call_id: str = "call_1", response_id: str = "r1"):
    return {
        "type": "response.function_call_arguments.done",
        "response_id": response_id,
        "call_id": call_id,
        "name": name,
        "arguments": json.dumps(arguments),
    }


def response_done(response_id: str = "r1", status: str = "completed", usage: dict | None = None):
    return {
        "type": "response.done",
        "response": {"id": response_id, "status": status, "output": [], "usage": usage},
    }


USAGE = {
    "total_tokens": 1500,
    "input_tokens": 1000,
    "output_tokens": 500,
    "input_token_details": {
        "text_tokens": 800,
        "audio_tokens": 200,
        "image_tokens": 0,
        "cached_tokens": 400,
        "cached_tokens_details": {"text_tokens": 400, "audio_tokens": 0, "image_tokens": 0},
    },
    "output_token_details": {"text_tokens": 100, "audio_tokens": 400},
}
