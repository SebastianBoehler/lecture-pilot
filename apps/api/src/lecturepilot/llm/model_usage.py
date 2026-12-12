"""One append-only metadata record per provider attempt, including validation retries."""

from __future__ import annotations

import asyncio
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
    def __init__(self, workspace_root: Path) -> None:
        self.path = workspace_root / "model-usage.jsonl"

    def record(self, **fields: Any) -> None:
        row = {"time": datetime.now(UTC).isoformat(), **fields}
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
        started = perf_counter()
        sent = None

        async def record(**result):
            if recorder is not None:
                await asyncio.to_thread(
                    recorder.record,
                    model=model,
                    stage=usage_stage,
                    request_id=request_id,
                    attempt=attempt,
                    queue_wait_ms=round((sent - started) * 1000, 3),
                    latency_ms=round((perf_counter() - sent) * 1000, 3),
                    **result,
                )

        try:
            async with asyncio.timeout(timeout_seconds + 5):
                async with model_request_slot(model):
                    if before_request is not None:
                        before_request()
                    sent = perf_counter()
                    response = await completion(**kwargs)
        except (Exception, asyncio.CancelledError) as exc:
            if sent is None:
                raise
            mark_model_usage_unknown()
            await record(status="failed", error_type=type(exc).__name__, total_tokens=None)
            if (
                isinstance(exc, asyncio.CancelledError)
                or attempt >= max_attempts
                or not is_retryable_provider_error(exc)
            ):
                raise
            delay = observe_provider_response(model, exc)
            await asyncio.sleep(max(2 ** (attempt - 1), delay) + uniform(0.0, 0.25))
            continue
        observe_provider_response(model, response)
        tokens = usage_tokens_from_response(response)
        accumulate_model_usage(response, tokens["total_tokens"])
        usage = (
            response.get("usage")
            if isinstance(response, dict)
            else getattr(response, "usage", None)
        )
        await record(
            status="succeeded", **(tokens if provider_usage_pair(usage) else {"total_tokens": None})
        )
        return response
    raise ValueError("At least one request attempt is required.")
