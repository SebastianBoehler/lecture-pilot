import json

import pytest

from lecturepilot.llm.model_usage import ModelUsageRecorder
from lecturepilot.llm.usage_report import estimate_usd


def test_pricing_distinguishes_cache_hits_and_one_hour_writes():
    row = dict(model="anthropic/claude-sonnet-5-5", input_tokens=100, output_tokens=10)
    regular = estimate_usd(row)
    assert estimate_usd(dict(row, cached_input_tokens=80)) < regular
    short = estimate_usd(dict(row, cache_write_input_tokens=80))
    assert short > regular
    assert estimate_usd(dict(row, cache_write_input_tokens=80, cache_write_1h_tokens=80)) > short
    assert estimate_usd(dict(row, model="openai/unpriced")) is None


def test_usage_includes_historical_estimates_and_unknown_attempts(client, tmp_path):
    assert client.get("/usage").json()["total"]["calls"] == 0
    recorder = ModelUsageRecorder(tmp_path, course_id="math")
    recorder.record(model="openai/gpt-4o", input_tokens=100, output_tokens=20, total_tokens=120)
    row = json.loads(recorder.path.read_text())
    assert row["estimated_cost_usd"] == pytest.approx(0.00045)
    row.pop("estimated_cost_usd")
    row["time"] = "2024-01-01T00:00:00+00:00"
    with recorder.path.open("a") as log:
        log.write(json.dumps(row) + "\ninvalid\n")
        log.write(json.dumps(dict(row, output_tokens="corrupt")) + "\n")
    recorder.record(model="openai/unknown", input_tokens=1, output_tokens=2, total_tokens=3)
    ModelUsageRecorder(tmp_path).record(model="openai/gpt-4o", total_tokens=None)
    report = client.get("/usage").json()
    assert report["unreadable_rows"] == 2
    assert report["today"]["total_tokens"] == 123
    assert report["by_course"]["math"]["calls"] == 3
    assert report["total"]["calls"] == 4
    assert report["total"]["unpriced_calls"] == 2
    assert report["total"]["unknown_token_calls"] == 1
    assert report["total"]["estimated_cost_usd"] == pytest.approx(0.0009)


def test_course_context_is_scoped_to_request(client):
    @client.app.get("/courses/{course_id}/test-record")
    def record(course_id: str):
        client.app.state.model_usage.record(model="openai/test", total_tokens=None)

    assert client.get("/courses/stats/test-record").is_success
    client.app.state.model_usage.record(model="openai/test", total_tokens=None)
    assert client.get("/usage").json()["by_course"]["stats"]["calls"] == 1


def test_usage_is_broken_down_by_stage(client):
    usage = client.app.state.model_usage
    usage.record(model="openai/gpt-4o", stage="study.grade", total_tokens=None)
    usage.record(model="openai/gpt-4o", stage="study.grade", total_tokens=None)
    usage.record(model="openai/gpt-4o", stage="study.lesson", total_tokens=None)
    usage.record(model="openai/gpt-4o", total_tokens=None)
    by_stage = client.get("/usage").json()["by_stage"]
    assert {k: v["calls"] for k, v in by_stage.items()} == {"study.grade": 2, "study.lesson": 1}
