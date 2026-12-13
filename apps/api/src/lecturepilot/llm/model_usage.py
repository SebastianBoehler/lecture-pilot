"""One append-only metadata record per provider attempt, including validation retries."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
import json
import logging
from pathlib import Path
from random import uniform
from time import perf_counter
from typing import Any
from uuid import uuid4

from lecturepilot.core.durable_files import exclusive_file_lock
from lecturepilot.llm.usage_report import current_course, estimate_usd
from lecturepilot.llm.model_usage_tokens import usage_tokens_from_response
from lecturepilot.llm.model_rate_limits import model_request_slot, observe_provider_response
from lecturepilot.llm.model_provider_errors import is_retryable_provider_error
from lecturepilot.llm.model_request_options import MODEL_REQUEST_TIMEOUT_SECONDS
from lecturepilot.llm.model_usage_total import (
    accumulate_model_usage,
    mark_model_usage_unknown,
    provider_usage_pair,
)

logger = logging.getLogger(__name__)


class ModelUsageRecorder:
    def __init__(self, workspace_root: Path, *, course_id: str | None = None) -> None:
        self.course_id = course_id
        self.path = workspace_root / "model-usage.jsonl"

    def record(self, **fields: Any) -> None:
        row = {
            "time": datetime.now(UTC).isoformat(),
            "course_id": self.course_id or current_course.get(),
            **fields,
        }
        if row.get("estimated_cost_usd") is None:  # callers with their own price table
            try:
                row["estimated_cost_usd"] = estimate_usd(row)
            except Exception:
                logger.exception("Model usage pricing failed")
                row["estimated_cost_usd"] = None
        try:
            with exclusive_file_lock(self.path), self.path.open("a", encoding="utf-8") as log:
                log.write(json.dumps(row) + "\n")
        except OSError:
            # Never repeat a paid request because recording failed.
            logger.exception("Model usage recording failed")


async def complete_with_usage(
    recorder: ModelUsageRecorder | None,
    completion: Callable[..., Awaitable[Any]],
    *,
    usage_stage: str | None = None,
    max_attempts: int = 2,
    before_request: Callable[[], None] | None = None,
    **kwargs: Any,
) -> Any:
    request_id = uuid4().hex
    model = str(kwargs.get("model") or "unknown")
    timeout_seconds = float(kwargs.get("timeout") or MODEL_REQUEST_TIMEOUT_SECONDS)
    for attempt in range(1, max_attempts + 1):
        try:
            async with model_attempt(
                recorder, model, usage_stage, before_request, request_id, attempt, timeout_seconds
            ) as result:
                response = await completion(**kwargs)
                result["response_envelope"] = response
        except (Exception, asyncio.CancelledError) as exc:
            if (
                isinstance(exc, asyncio.CancelledError)
                or attempt >= max_attempts
                or not is_retryable_provider_error(exc)
            ):
                raise
            delay = observe_provider_response(model, exc)
            await asyncio.sleep(max(2 ** (attempt - 1), delay) + uniform(0.0, 0.25))
            continue
        return response
    raise ValueError("At least one request attempt is required.")


@asynccontextmanager
async def model_attempt(
    recorder,
    model,
    stage,
    before_request=None,
    request_id=None,
    attempt=1,
    timeout_seconds=MODEL_REQUEST_TIMEOUT_SECONDS,
):
    """Hold a slot through the last streamed byte. Never replay a partially delivered stream."""
    started = perf_counter()
    sent = None
    result = {}
    fields = {"status": "incomplete", "total_tokens": None}
    try:
        async with asyncio.timeout(timeout_seconds + 5):
            async with model_request_slot(model):
                if before_request is not None:
                    before_request()
                sent = perf_counter()
                yield result
        if result:
            response = result["response_envelope"]
            observe_provider_response(model, response)
            tokens = usage_tokens_from_response(response)
            accumulate_model_usage(response, tokens["total_tokens"])
            usage = (
                response.get("usage")
                if isinstance(response, dict)
                else getattr(response, "usage", None)
            )
            fields = {
                "status": "succeeded",
                **(tokens if provider_usage_pair(usage) else {"total_tokens": None}),
            }
    except (Exception, asyncio.CancelledError) as exc:
        fields.update(status="failed", error_type=type(exc).__name__)
        raise
    finally:
        if sent is not None:
            if fields["status"] != "succeeded":
                mark_model_usage_unknown()
            if recorder is not None:
                await asyncio.to_thread(
                    recorder.record,
                    model=model,
                    stage=stage,
                    request_id=request_id or uuid4().hex,
                    attempt=attempt,
                    queue_wait_ms=round((sent - started) * 1000, 3),
                    latency_ms=round((perf_counter() - sent) * 1000, 3),
                    **fields,
                )
