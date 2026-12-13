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


async def test_transport_retry_records_unknown_cost_then_success(tmp_path, monkeypatch):
    import json
    from lecturepilot.llm.model_usage import ModelUsageRecorder

    calls = 0

    async def completion(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TimeoutError("private message")
        return {
            "usage": {
                "prompt_tokens": 12,
                "completion_tokens": 2,
                "prompt_tokens_details": {"cache_write_tokens": 6},
            }
        }

    async def no_wait(seconds):
        pass

    monkeypatch.setattr("lecturepilot.llm.model_usage.asyncio.sleep", no_wait)
    await complete_with_usage(ModelUsageRecorder(tmp_path), completion, model="openai/test")
    content = (tmp_path / "model-usage.jsonl").read_text()
    assert "private message" not in content
    failed, success = map(json.loads, content.splitlines())
    assert failed["request_id"] == success["request_id"]
    assert failed["attempt"] == 1 and failed["total_tokens"] is None
    assert success["attempt"] == 2 and success["total_tokens"] == 14
    assert success["cache_write_input_tokens"] == 6
