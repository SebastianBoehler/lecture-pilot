import asyncio
from threading import Event

import pytest

from lecturepilot.llm.model_usage import complete_with_usage


@pytest.mark.parametrize("failed", [False, True])
async def test_slow_recorder_runs_off_event_loop(failed):
    loop = asyncio.get_running_loop()
    started, release = asyncio.Event(), Event()
    recorded = []

    class Recorder:
        def record(self, **kwargs):
            loop.call_soon_threadsafe(started.set)
            recorded.append((kwargs, release.wait(2)))

    async def completion(**kwargs):
        if failed:
            raise ValueError("provider rejected request")
        return {"usage": {"prompt_tokens": 2, "completion_tokens": 1}}

    task = asyncio.create_task(
        complete_with_usage(Recorder(), completion, model="openai/test", usage_stage="tutor")
    )
    await asyncio.wait_for(started.wait(), timeout=3)
    release.set()
    if failed:
        with pytest.raises(ValueError, match="provider rejected"):
            await task
    else:
        await task
    ((row, responsive),) = recorded
    assert responsive
    assert row["stage"] == "tutor"
    assert row["total_tokens"] == (None if failed else 3)
    assert row["latency_ms"] >= 0 and row["queue_wait_ms"] >= 0
