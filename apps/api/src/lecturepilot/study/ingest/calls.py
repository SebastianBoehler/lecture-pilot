"""Shared plumbing for structured ingestion calls: schemas, validation and step metering."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel, ConfigDict, ValidationError

from lecturepilot.llm.model_client import ModelExecutionError
from lecturepilot.llm.provider_json_schema import provider_json_schema
from lecturepilot.study.ingest.artifacts import ArtifactStore
from lecturepilot.study.ingest.model_client import IngestModel, ModelRequest
from lecturepilot.study.ingest.notation import check_texts
from lecturepilot.study.ingest.records import StepStatus

T = TypeVar("T")


class Output(BaseModel):
    """Closed provider output model; semantic checks run in each step's validator."""

    model_config = ConfigDict(extra="forbid")


def schema(model: type[Output]) -> dict:
    return provider_json_schema(model)


def parser(
    model: type[Output], check: Callable[[Output], None] | None = None, *, text: bool = True
):
    """A validator for ModelRequest: parse, reject garbled math in any string (unless `text`
    is False, for the lenient check of a saved result), run semantic checks, return the dict."""

    def validate(output: dict) -> dict:
        try:
            parsed = model.model_validate(output)
        except ValidationError as exc:
            raise ValueError(f"output does not match the schema: {exc.errors()[:3]}") from exc
        dumped = parsed.model_dump(mode="json")
        if text:
            check_texts(dumped)
        if check is not None:
            check(parsed)
        return dumped

    return validate


class SealedLeak(RuntimeError):
    """A request would have carried sealed material to a model. Never sent."""


class MissingArtifact(RuntimeError):
    """Offline rebuilds use saved artifacts only; this call has none yet."""


class OfflineModel:
    async def complete(self, request: ModelRequest):
        raise MissingArtifact(f"{request.step} has no saved result yet; run ingestion again.")


@dataclass
class StepRunner:
    """Run cached structured calls for one step and meter calls and tokens."""

    model: IngestModel
    store: ArtifactStore
    status: dict[str, StepStatus]
    guard: Callable[[ModelRequest], None] | None = None
    on_change: Callable[[], Awaitable[None]] | None = None

    def step(self, name: str) -> StepStatus:
        return self.status.setdefault(name, StepStatus())

    async def cached(
        self, step: str, key: str, valid: Callable[[dict], object] | None = None
    ) -> dict | None:
        found = await asyncio.to_thread(self.store.get, step, key)
        if found is not None and valid is not None:
            try:
                valid(found["output"])
            except (KeyError, TypeError, ValueError):
                found = None  # fails the step's current checks: derive it again
        if found is not None:
            self.step(step).cached += 1
        return found

    async def call(
        self,
        request: ModelRequest,
        key: str,
        *,
        extra: dict | None = None,
        tolerate: Callable[[dict], object] | None = None,
    ) -> dict:
        """Return the saved artifact for `key`, or make the call and save it as a resume point.
        With `tolerate`, a saved artifact that fails the request's current validator is redone
        when a model is available; if none can produce a valid one, it is kept only when it
        passes `tolerate` (the checks a stale result must still meet)."""
        valid = request.validate if tolerate is not None else None
        found = await self.cached(request.step, key, valid)
        if found is not None:
            return found
        try:
            return await self._call(request, key, extra)
        except (MissingArtifact, ModelExecutionError, ValueError) as exc:
            stale = await self.cached(request.step, key, tolerate) if tolerate else None
            if stale is None:
                raise
            if not isinstance(exc, MissingArtifact):  # offline is no failure; a failed redo is
                meter = self.step(request.step)
                note = f"{request.step}: redo failed ({type(exc).__name__}); kept the saved result"
                meter.errors = [*meter.errors[-19:], note]
            return stale

    async def _call(self, request: ModelRequest, key: str, extra: dict | None) -> dict:
        if self.guard is not None:
            self.guard(request)
        reply = await self.model.complete(request)
        meter = self.step(request.step)
        meter.calls += 1
        if reply.input_tokens is None or reply.output_tokens is None:
            meter.tokens_unknown += 1
        else:
            meter.input_tokens += reply.input_tokens
            meter.output_tokens += reply.output_tokens
        output = request.validate(reply.output) if request.validate else reply.output
        record = await _uncancelled(
            asyncio.to_thread(
                self.store.put, request.step, key, {"output": output, **(extra or {})}
            )
        )
        if self.on_change is not None:
            await self.on_change()
        return record

    async def put(self, step: str, key: str, value: dict) -> dict:
        return await _uncancelled(asyncio.to_thread(self.store.put, step, key, value))


async def _uncancelled(work: Awaitable[T]) -> T:
    """Finish saving a paid result before honouring a cancellation (a sibling unit failed).

    Cancelling a plain `to_thread` await also cancels the queued write, so a resumed run
    would pay for the same call again.
    """
    task = asyncio.ensure_future(work)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise
