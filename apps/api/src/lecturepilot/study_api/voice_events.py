"""Sideband event handling for a voice call: captions, tool calls, usage and history.

Captions carry the conversation item id, the speaker and an `order` (item creation order), so
the web merges a late learner transcript into the right place. Tool calls run once per
`call_id`, server-side, in a worker thread; their outputs go back only to the provider. After
a completed response whose tool outputs were sent, the tutor continues (`response.create`)
unless the learner is talking. A barge-in marks the reply interrupted; the heard prefix is
unknown, so its caption text is dropped. Turns join the tutor history (`modality: voice`)
once played in full, at the learner's next turn, or when the call ends.
"""

from __future__ import annotations

import asyncio
import json
import logging

from lecturepilot.llm.realtime_usage import estimate_usd, record_response
from lecturepilot.study_api.tutor_gate import append_turns

log = logging.getLogger(__name__)
QUIET_ERRORS = {"response_cancel_not_active", "input_audio_buffer_commit_empty"}


class VoiceEvents:
    def __init__(self) -> None:
        self.response_id: str | None = None
        self.speaking = False
        self.await_commit = False
        self.cancelled: set[str] = set()
        self.items: list[str] = []  # message items in creation order
        self.turns: dict[str, dict] = {}  # item id -> {role, text, final, interrupted}
        self.saved: set[str] = set()
        self.handled_calls: set[str] = set()
        self.tool_tasks: dict[str, list[asyncio.Task]] = {}
        self.cost = 0.0
        self.tokens = {"input_tokens": 0, "output_tokens": 0, "responses": 0}

    def usage(self) -> dict:
        return {"cost_usd": round(self.cost, 6), **self.tokens}

    # -- captions -----------------------------------------------------------------------
    def _turn(self, item_id: str, role: str) -> dict:
        if item_id not in self.turns:
            self.items.append(item_id)
            self.turns[item_id] = {"role": role, "text": "", "final": False}
        return self.turns[item_id]

    def _caption(self, item_id: str, **extra) -> None:
        turn = self.turns[item_id]
        self.publish(
            {
                "type": "caption",
                "item_id": item_id,
                "role": turn["role"],
                "order": self.items.index(item_id),
                "text": turn["text"],
                "final": turn["final"],
                **extra,
            }
        )

    def _added(self, item: dict) -> None:
        if item.get("type") == "message" and item.get("role") in ("user", "assistant"):
            if item["role"] == "user" and not any(
                c.get("type") == "input_audio" for c in item.get("content") or []
            ):
                return  # only spoken learner turns are captions
            self._turn(item["id"], item["role"])

    # -- dispatch -----------------------------------------------------------------------
    async def handle(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "conversation.item.added":
            self._added(event.get("item") or {})
        elif kind == "conversation.item.input_audio_transcription.delta":
            turn = self._turn(event["item_id"], "user")
            turn["text"] += event.get("delta") or ""
            self._caption(event["item_id"])
        elif kind == "conversation.item.input_audio_transcription.completed":
            turn = self._turn(event["item_id"], "user")
            turn.update(text=(event.get("transcript") or "").strip(), final=True)
            self._caption(event["item_id"])
            self.heard()
            await self._flush()
        elif kind == "conversation.item.input_audio_transcription.failed":
            turn = self._turn(event["item_id"], "user")
            turn.update(text="", final=True, failed=True)
            self._caption(event["item_id"], unavailable=True)
        elif kind == "response.created":
            self.response_id = (event.get("response") or {}).get("id")
            self.publish({"type": "state", "state": "thinking"})
        elif kind == "response.output_audio_transcript.delta":
            turn = self._turn(event["item_id"], "assistant")
            if not turn.get("interrupted"):
                turn["text"] += event.get("delta") or ""
                self._caption(event["item_id"])
        elif kind == "response.output_audio_transcript.done":
            turn = self._turn(event["item_id"], "assistant")
            if not turn.get("interrupted"):
                turn.update(text=(event.get("transcript") or "").strip(), final=True)
                self._caption(event["item_id"])
        elif kind == "conversation.item.truncated":
            if (item_id := event.get("item_id")) in self.turns:
                self.turns[item_id].update(text="", final=True, interrupted=True)
                self._caption(item_id, interrupted=True)
        elif kind == "output_audio_buffer.started":
            self.speaking = True
            self.publish({"type": "state", "state": "speaking"})
        elif kind in ("output_audio_buffer.stopped", "output_audio_buffer.cleared"):
            self.speaking = False
            if self.response_id is None:
                self.publish({"type": "state", "state": "ready"})
            if kind == "output_audio_buffer.stopped":  # played in full: safe to save
                await self._flush()
        elif kind == "response.function_call_arguments.done":
            self._tool_call(event)
        elif kind == "response.done":
            await self._response_done(event.get("response") or {})
        elif kind == "input_audio_buffer.committed":
            if self.await_commit:
                self.await_commit = False
                await self.respond()
        elif kind == "error":
            self._error(event.get("error") or {})

    def _error(self, error: dict) -> None:
        code = str(error.get("code") or "")
        if code == "input_audio_buffer_commit_empty":
            self.await_commit = False
            self.publish({"type": "state", "state": "ready"})
        if code not in QUIET_ERRORS:
            log.warning("voice provider error %s", code or error.get("type"))
            self.publish({"type": "notice", "code": code or "provider_error"})

    # -- tools --------------------------------------------------------------------------
    def _tool_call(self, event: dict) -> None:
        call_id = event.get("call_id")
        if not call_id or call_id in self.handled_calls:
            return
        self.handled_calls.add(call_id)
        response_id = str(event.get("response_id") or "")
        task = self._spawn(
            self._run_tool(response_id, call_id, str(event.get("name")), event.get("arguments"))
        )
        self.tool_tasks.setdefault(response_id, []).append(task)

    async def _run_tool(self, response_id: str, call_id: str, name: str, raw) -> None:
        from lecturepilot.study_api.voice_gate import violation

        try:
            arguments = json.loads(raw or "{}")
        except ValueError:
            arguments = None
        if reason := await asyncio.to_thread(violation, self.store, self.course_id, self.scope):
            await self.end(reason)
            return
        if response_id in self.cancelled:
            output = json.dumps({"error": "Not shown: the learner interrupted you."})
        elif not isinstance(arguments, dict):
            output = json.dumps({"error": "Arguments must be a JSON object."})
        else:
            output = await asyncio.to_thread(self.toolbox.run, name, arguments)
        ok = '"error"' not in output[:12]
        self.publish({"type": "activity", "tool": name, "ok": ok})
        item = {"type": "function_call_output", "call_id": call_id, "output": output}
        await self.send({"type": "conversation.item.create", "item": item})

    async def _response_done(self, response: dict) -> None:
        response_id = response.get("id")
        if response_id == self.response_id:
            self.response_id = None
        status = response.get("status")
        fields = await asyncio.to_thread(
            record_response, self.recorder, self.model, self.call_id, response
        )
        if fields is not None:
            self.cost += estimate_usd(self.model, fields) or 0.0
            self.tokens["input_tokens"] += fields["input_tokens"]
            self.tokens["output_tokens"] += fields["output_tokens"]
        self.tokens["responses"] += 1
        self.publish({"type": "usage", **self.usage()})
        tasks = self.tool_tasks.pop(str(response_id or ""), [])
        if tasks:
            self._spawn(self._continue(tasks, status))
        elif not self.speaking:
            self.publish({"type": "state", "state": "ready"})
        if not self.speaking:  # audio still playing may yet be cut: save after playback
            await self._flush()

    async def _continue(self, tasks: list[asyncio.Task], status: str | None) -> None:
        await asyncio.gather(*tasks, return_exceptions=True)
        if status == "completed" and not self.ptt_down and self.response_id is None:
            await self.send({"type": "response.create"})

    # -- history ------------------------------------------------------------------------
    async def _flush(self, final: bool = False) -> None:
        if turns := self.finished_turns(final):
            await asyncio.to_thread(self._save, turns)

    def finished_turns(self, final: bool) -> list[dict]:
        """Unsaved finished turns in conversation order; at the end, everything with text."""
        turns = []
        for item_id in self.items:
            turn = self.turns[item_id]
            if item_id in self.saved:
                continue
            if not turn["final"] and not final:
                break
            self.saved.add(item_id)
            text = "[interrupted]" if turn.get("interrupted") else turn["text"].strip()
            if text:
                turns.append({"role": turn["role"], "text": text, "modality": "voice"})
        return turns

    def _save(self, turns: list[dict]) -> None:
        scope = self.scope
        append_turns(
            self.store,
            self.course_id,
            scope.tutor.history_id,
            scope.attempt_id,
            scope.concept_id,
            turns,
        )
