"""Sideband event handling for a voice call: captions, tool calls, usage and history.

Captions carry the item id, the speaker and an `order` (item creation order), so the web
merges a late learner transcript into place. Tool calls run once per `call_id`, server-side;
their outputs go back only to the provider. After a completed response whose tool outputs
were sent, the tutor continues (`response.create`) unless the learner talked or stopped it
after the response began (`epoch` when it was created or its first tool call arrived).
Turns join the tutor history (`modality: voice`) in order: a learner turn once its transcript
is final, a tutor turn once its audio played in full (`output_audio_buffer.stopped`; the
caption then carries `played`). A buffer clear or the end of the call cuts every tutor turn
not yet confirmed as played: it is saved as "[interrupted]" without text, so unheard or
provisional text never reaches a later session's instructions.
"""

from __future__ import annotations

import asyncio
import json
import logging

from lecturepilot.llm.realtime_usage import estimate_usd, record_response, record_transcription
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
        self.epoch = 0  # bumped by every barge-in, stop and hang-up
        self.epochs: dict[str, int] = {}  # response id -> epoch when it began
        self.cost = 0.0
        self.cost_known = True  # False once any usage could not be priced
        self.tokens = {"input_tokens": 0, "output_tokens": 0, "responses": 0}

    def usage(self) -> dict:
        cost = round(self.cost, 6) if self.cost_known else None
        return {"cost_usd": cost, **self.tokens}

    def _add_cost(self, cost: float | None) -> None:
        self.cost_known, self.cost = self.cost_known and cost is not None, self.cost + (cost or 0)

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
                "played": bool(turn.get("played")),
                "interrupted": bool(turn.get("interrupted")),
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
            cost = await asyncio.to_thread(
                record_transcription, self.recorder, self.call_id, event["item_id"],
                event.get("usage"),
            )  # fmt: skip
            self._add_cost(cost)
            self.publish({"type": "usage", **self.usage()})
            await self._flush()
        elif kind == "conversation.item.input_audio_transcription.failed":
            turn = self._turn(event["item_id"], "user")
            turn.update(text="", final=True, failed=True)
            self._caption(event["item_id"], unavailable=True)
        elif kind == "response.created":
            self.response_id = (event.get("response") or {}).get("id")
            self.epochs.setdefault(str(self.response_id or ""), self.epoch)
            self.publish({"type": "state", "state": "thinking"})
        elif kind == "response.output_audio_transcript.delta":
            turn = self._turn(event["item_id"], "assistant")
            turn.setdefault("response", event.get("response_id"))
            if not turn.get("interrupted"):
                turn["text"] += event.get("delta") or ""
                self._caption(event["item_id"])
        elif kind == "response.output_audio_transcript.done":
            turn = self._turn(event["item_id"], "assistant")
            turn.setdefault("response", event.get("response_id"))
            if not turn.get("interrupted"):
                turn.update(text=(event.get("transcript") or "").strip(), final=True)
                self._caption(event["item_id"])
                await self._flush()
        elif kind == "conversation.item.truncated":
            if (item_id := event.get("item_id")) in self.turns:
                self._cut(item_id)
        elif kind == "output_audio_buffer.started":
            self.speaking = True
            self.publish({"type": "state", "state": "speaking"})
        elif kind in ("output_audio_buffer.stopped", "output_audio_buffer.cleared"):
            self.speaking = False
            if self.response_id is None:
                self.publish({"type": "state", "state": "ready"})
            if kind == "output_audio_buffer.stopped":  # played in full: safe to save
                self._played(event.get("response_id"))
            else:  # dropped: nothing queued and unconfirmed was heard in full
                self.cut_unplayed()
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

    def _cut(self, item_id: str) -> None:
        turn = self.turns[item_id]
        if turn.get("interrupted") or turn.get("played"):
            return
        turn.update(text="", final=True, interrupted=True)
        self._caption(item_id)

    def cut_unplayed(self) -> None:
        for item_id in self.items:
            if self.turns[item_id]["role"] == "assistant":
                self._cut(item_id)

    def _played(self, response_id: str | None) -> None:
        """The output buffer drained after `response_id`. It plays in order, so every tutor
        turn bound to a response and queued up to that response's last item was heard. A turn
        whose response is still unknown is never confirmed by another response's drain."""
        if not response_id:
            return
        last = -1
        for index, item_id in enumerate(self.items):
            turn = self.turns[item_id]
            if turn["role"] == "assistant" and turn.get("response") == response_id:
                last = index
        for item_id in self.items[: last + 1]:
            turn = self.turns[item_id]
            bound = turn["role"] == "assistant" and turn.get("response")
            if bound and not (turn.get("interrupted") or turn.get("played")):
                turn["played"] = True
                self._caption(item_id)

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
        self.epochs.setdefault(response_id, self.epoch)  # a Stop from here on ends the turn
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
        if status == "failed":  # e.g. insufficient_quota: the learner must not hear only silence
            self._error((response.get("status_details") or {}).get("error") or {})
        if status != "completed" or response_id in self.cancelled:
            outputs = {o.get("id") for o in response.get("output") or [] if isinstance(o, dict)}
            for item_id, turn in self.turns.items():
                if turn["role"] == "assistant" and (
                    item_id in outputs
                    or (response_id and turn.get("response") == response_id)
                    or not turn.get("response")  # unbound: it may be this response's speech
                ):
                    self._cut(item_id)
        fields = await asyncio.to_thread(
            record_response, self.recorder, self.model, self.call_id, response
        )
        self._add_cost(estimate_usd(self.model, fields) if fields else None)
        if fields:
            self.tokens["input_tokens"] += fields["input_tokens"]
            self.tokens["output_tokens"] += fields["output_tokens"]
        self.tokens["responses"] += 1
        self.publish({"type": "usage", **self.usage()})
        key = str(response_id or "")
        tasks, began = self.tool_tasks.pop(key, []), self.epochs.pop(key, self.epoch)
        if tasks:
            stopped = response_id in self.cancelled
            self._spawn(self._continue(tasks, None if stopped else status, began))
        elif not self.speaking:
            self.publish({"type": "state", "state": "ready"})
        if not self.speaking:  # audio still playing may yet be cut: save after playback
            await self._flush()

    async def _continue(self, tasks: list[asyncio.Task], status: str | None, epoch: int) -> None:
        await asyncio.gather(*tasks, return_exceptions=True)
        if status == "completed" and not self.ptt_down and self.response_id is None:
            await self.respond(epoch)

    # -- history ------------------------------------------------------------------------
    async def _flush(self, final: bool = False) -> None:
        if turns := self.finished_turns(final):
            await asyncio.to_thread(self._save, turns)

    def finished_turns(self, final: bool) -> list[dict]:
        """Unsaved finished turns in conversation order. At the end of the call, an unplayed
        tutor turn becomes "[interrupted]" and an unfinished learner transcript is dropped."""
        turns = []
        for item_id in self.items:
            turn = self.turns[item_id]
            if item_id in self.saved:
                continue
            tutor = turn["role"] == "assistant"
            played = turn.get("played") and turn["final"]
            done = (turn.get("interrupted") or played) if tutor else turn["final"]
            if not done and not final:
                break
            self.saved.add(item_id)
            if tutor and not played:
                text = "[interrupted]" if turn["text"] or turn.get("interrupted") else ""
            else:
                text = turn["text"].strip() if turn["final"] else ""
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
