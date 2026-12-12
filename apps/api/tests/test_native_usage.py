import json

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RequestUsage

from lecturepilot.core.models import ProviderSettings
from lecturepilot.llm.model_budget import model_budget, ModelBudgetExceeded
from lecturepilot.llm.model_usage import ModelUsageRecorder
from lecturepilot.llm.native_completion import native_completion


@pytest.mark.parametrize("limit", [1, 3])
async def test_validation_retry_costs_one_record_and_one_budget_slot_per_request(tmp_path, limit):
    calls = 0

    def respond(messages, info):
        nonlocal calls
        calls += 1
        return ModelResponse(
            parts=[TextPart(json.dumps({"value": calls}))],
            usage=RequestUsage(input_tokens=10, output_tokens=2),
        )

    def validate(output):
        if output["value"] < 2:
            raise ValueError("Retry")
        return output

    async def run():
        return await native_completion(
            settings=ProviderSettings(
                provider="openai", model="openai/test", api_key_env="KEY", capabilities=set()
            ),
            model=FunctionModel(respond),
            recorder=ModelUsageRecorder(tmp_path),
            stage="practice",
            messages=[{"role": "user", "content": "private message"}],
            response_format={
                "json_schema": {
                    "schema": {"type": "object", "properties": {"value": {"type": "integer"}}}
                }
            },
            validate=validate,
        )

    with model_budget(request_limit=limit):
        if limit == 1:
            with pytest.raises(ModelBudgetExceeded):
                await run()
        else:
            assert await run() == {"value": 2}

    log = (tmp_path / "model-usage.jsonl").read_text()
    assert "private message" not in log
    rows = [json.loads(line) for line in log.splitlines()]
    assert len(rows) == calls == min(limit, 2)
    assert all(row["stage"] == "practice" and row["total_tokens"] == 12 for row in rows)
