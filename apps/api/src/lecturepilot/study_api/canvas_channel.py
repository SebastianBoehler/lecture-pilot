"""Where validated canvas commands go: the text NDJSON stream or a voice call's SSE stream.

A command is `{id, seq, type, payload}`. Text chat sends it with the stream and does not
wait (there is no text ack route): the tool result only says it was sent. A voice call
publishes it on the call's event stream and waits briefly for `POST /voice/{id}/ack`, which
the web sends only once the target is painted and visible; the tool result tells the model
whether that happened, so it says "look here" only for visible views.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from lecturepilot.study_api.store import new_id

ACK_SECONDS = 3.0
ACK_STATUSES = ("shown", "deferred", "failed")


class TextCanvas:
    """Commands for one text turn, drained into the NDJSON stream as they appear."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seq = 0
        self._pending: list[dict] = []

    def push(self, kind: str, payload: dict) -> dict:
        with self._lock:
            self._seq += 1
            command = {"id": new_id("cmd"), "seq": self._seq, "type": kind, "payload": payload}
            self._pending.append(command)
        return command

    def drain(self) -> list[dict]:
        with self._lock:
            pending, self._pending = self._pending, []
        return pending

    def confirm(self, command: dict) -> dict:
        return {"sent": True, "visible": "unconfirmed", "note": "Sent to the learner's screen."}


class VoiceCanvas:
    """Commands of one voice call; `publish` delivers them to the call's event stream."""

    def __init__(self, publish: Callable[[dict], None], timeout: float | None = None) -> None:
        self._publish = publish
        self._timeout = ACK_SECONDS if timeout is None else timeout
        self._lock = threading.Lock()
        self._seq = 0
        self._waiting: dict[str, threading.Event] = {}
        self._acks: dict[str, dict] = {}

    def push(self, kind: str, payload: dict) -> dict:
        with self._lock:
            self._seq += 1
            command = {"id": new_id("cmd"), "seq": self._seq, "type": kind, "payload": payload}
            self._waiting[command["id"]] = threading.Event()
        self._publish({"type": "canvas", "command": command})
        return command

    def ack(self, command_id: str, status: str, detail: str | None = None) -> bool:
        """Record the first acknowledgement; repeats and unknown ids are ignored (False)."""
        with self._lock:
            event = self._waiting.get(command_id)
            if event is None or command_id in self._acks:
                return False
            self._acks[command_id] = {"status": status, "detail": (detail or "")[:200]}
        event.set()
        return True

    def confirm(self, command: dict) -> dict:
        event = self._waiting.get(command["id"])
        if event is not None:
            event.wait(self._timeout)
        ack = self._acks.get(command["id"])
        if ack is None:
            return {
                "sent": True,
                "visible": False,
                "note": "Not confirmed on screen yet; do not say it is visible.",
            }
        if ack["status"] == "shown":
            return {"sent": True, "visible": True}
        note = (
            "The learner paused following; the view waits until they resume."
            if ack["status"] == "deferred"
            else f"The screen could not show it ({ack['detail'] or 'failed'})."
        )
        return {"sent": True, "visible": False, "note": note}
