"""One live voice call: its event stream for the web, turn control, deadlines and hang-up.

The provider's events arrive on the sideband and are handled in `voice_events.py`. The web
reads `events` (SSE, resumable by number) and drives push-to-talk with `ptt`. Deadlines use
server time: 30 minutes per call, 3 minutes without learner speech, and the integrity check
(`voice_gate.violation`) every few seconds. `end` is idempotent and always hangs up.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

from lecturepilot.llm.realtime import RealtimeClient, Sideband
from lecturepilot.llm.usage_report import current_course
from lecturepilot.study_api.store import StudyStore, now
from lecturepilot.study_api.voice_events import VoiceEvents
from lecturepilot.study_api.voice_gate import LISTEN, VoiceScope, violation
from lecturepilot.study_api.voice_prompt import LISTEN_RESPONSE

log = logging.getLogger(__name__)
MAX_SECONDS = 30 * 60
SILENCE_SECONDS = 3 * 60
CHECK_SECONDS = 5.0
BACKLOG = 4_000
PTT_ACTIONS = ("down", "up", "cancel", "stop")
KEEP_ENDED = 4


class VoiceCall(VoiceEvents):
    def __init__(
        self,
        *,
        voice_id: str,
        course_id: str,
        store: StudyStore,
        client: RealtimeClient,
        call_id: str,
        sideband: Sideband,
        scope: VoiceScope,
        toolbox: Any,
        recorder: Any,
        model: str,
    ) -> None:
        super().__init__()
        self.voice_id, self.course_id, self.store = voice_id, course_id, store
        self.client, self.call_id, self.sideband = client, call_id, sideband
        self.scope, self.toolbox, self.recorder, self.model = scope, toolbox, recorder, model
        self.loop = asyncio.get_running_loop()
        self.started = time.monotonic()
        self.last_speech = self.started
        self.ended: str | None = None
        self.ptt_down = False
        self._events: list[dict] = []
        self._offset = 0
        self._changed = asyncio.Event()
        self._send_lock = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()

    # -- the web's event stream ---------------------------------------------------------
    def publish(self, event: dict) -> None:
        """Append one event (event-loop thread only). Use `publish_threadsafe` elsewhere."""
        number = self._offset + len(self._events) + 1
        self._events.append({**event, "n": number})
        if len(self._events) > BACKLOG:
            drop = len(self._events) - BACKLOG
            self._events, self._offset = self._events[drop:], self._offset + drop
        changed, self._changed = self._changed, asyncio.Event()
        changed.set()

    def publish_threadsafe(self, event: dict) -> None:
        self.loop.call_soon_threadsafe(self.publish, event)

    async def stream(self, after: int = 0, heartbeat: float = 15.0) -> AsyncIterator[dict | None]:
        """Events numbered above `after`; None is a heartbeat. Ends after `ended`."""
        cursor = max(after, self._offset)
        while True:
            waiter = self._changed
            while cursor < self._offset + len(self._events):
                event = self._events[cursor - self._offset]
                cursor += 1
                yield event
                if event["type"] == "ended":
                    return
            try:
                await asyncio.wait_for(waiter.wait(), heartbeat)
            except TimeoutError:
                yield None

    def clock(self) -> dict:
        return {
            "elapsed_seconds": round(time.monotonic() - self.started, 1),
            "silent_seconds": round(time.monotonic() - self.last_speech, 1),
            "max_seconds": MAX_SECONDS,
            "silence_seconds": SILENCE_SECONDS,
        }

    # -- lifecycle ----------------------------------------------------------------------
    def start(self) -> None:
        self.publish(
            {
                "type": "ready",
                "voice_id": self.voice_id,
                "history_id": self.scope.tutor.history_id,
                "mode": self.scope.mode,
                "model": self.model,
                "started_at": now().isoformat(),
                **self.clock(),
            }
        )
        self._spawn(self._read())
        self._spawn(self._watch())
        if self.scope.mode != LISTEN:
            self._spawn(self.send({"type": "response.create"}))  # the tutor opens

    def _spawn(self, coroutine) -> asyncio.Task:
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def send(self, event: dict) -> None:
        if self.ended is not None:
            return
        async with self._send_lock:
            try:
                await self.sideband.send(event)
            except Exception:  # the reader notices the closed socket and ends the call
                log.info("voice sideband send failed (%s)", event.get("type"))

    async def _read(self) -> None:
        current_course.set(self.course_id)
        while self.ended is None:
            event = await self.sideband.recv()
            if event is None:
                await self.end("connection_lost")
                return
            try:
                await self.handle(event)
            except Exception:
                log.exception("voice event %s failed", event.get("type"))

    async def _watch(self) -> None:
        while self.ended is None:
            await asyncio.sleep(CHECK_SECONDS)
            await self.check()

    async def check(self) -> None:
        clock = self.clock()
        if clock["elapsed_seconds"] >= MAX_SECONDS:
            await self.end("time_limit")
        elif clock["silent_seconds"] >= SILENCE_SECONDS and not self.ptt_down:
            await self.end("silence")
        elif reason := await asyncio.to_thread(violation, self.store, self.course_id, self.scope):
            await self.end(reason)

    async def end(self, reason: str) -> None:
        if self.ended is not None:
            return
        self.ended = reason
        await self._flush(final=True)
        self.publish({"type": "ended", "reason": reason, **self.clock(), **self.usage()})
        log.info("voice call ended: %s", reason)
        try:
            await self.client.hangup(self.call_id)
        finally:
            try:
                await self.sideband.close()
            except Exception:
                pass
            current = asyncio.current_task()
            for task in list(self._tasks):
                if task is not current:
                    task.cancel()

    # -- push-to-talk -------------------------------------------------------------------
    def heard(self) -> None:
        self.last_speech = time.monotonic()
        self.publish({"type": "clock", **self.clock()})

    async def ptt(self, action: str) -> None:
        if action == "down":
            self.ptt_down = True
            self.heard()
            await self.interrupt()
            await self.send({"type": "input_audio_buffer.clear"})
        elif action == "up":
            if not self.ptt_down:
                return  # a late or repeated release never submits
            self.ptt_down = False
            self.heard()
            self.await_commit = True
            await self.send({"type": "input_audio_buffer.commit"})
        elif action == "cancel":
            self.ptt_down = False
            await self.send({"type": "input_audio_buffer.clear"})
        elif action == "stop":
            await self.interrupt()

    async def interrupt(self) -> None:
        """Barge-in: cancel the running reply and drop its unplayed audio."""
        if self.response_id is None and not self.speaking:
            return
        if self.response_id is not None:
            self.cancelled.add(self.response_id)
            await self.send({"type": "response.cancel"})
        await self.send({"type": "output_audio_buffer.clear"})
        self.publish({"type": "state", "state": "interrupted"})

    async def respond(self) -> None:
        if self.scope.mode == LISTEN:
            await self.send({"type": "response.create", "response": LISTEN_RESPONSE})
        else:
            await self.send({"type": "response.create"})


class VoiceCalls:
    """The process-local registry: one active call at a time (a new call replaces it)."""

    def __init__(self) -> None:
        self.calls: dict[str, VoiceCall] = {}

    def get(self, course_id: str, voice_id: str) -> VoiceCall | None:
        call = self.calls.get(voice_id)
        return call if call is not None and call.course_id == course_id else None

    async def replace(self, call: VoiceCall) -> None:
        for other in list(self.calls.values()):
            if other.ended is None:
                await other.end("replaced")
        ended = [k for k, v in self.calls.items() if v.ended is not None]
        for key in ended[: max(0, len(ended) - KEEP_ENDED)]:  # stale tabs still read `ended`
            del self.calls[key]
        self.calls[call.voice_id] = call
