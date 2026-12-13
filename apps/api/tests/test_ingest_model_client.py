"""The native ingestion client sends text, a cache boundary and page images, with no tools."""

import json

from pydantic_ai.messages import BinaryContent, CachePoint, ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
import pytest

from lecturepilot.core.models import ProviderSettings
from lecturepilot.llm.model_client import ModelExecutionError
from lecturepilot.llm.model_usage import ModelUsageRecorder
from lecturepilot.study.ingest.calls import Output, parser, schema
from lecturepilot.study.ingest.model_client import ModelRequest, NativeIngestModel, PageImage

SETTINGS = ProviderSettings(
    provider="openai", model="openai/test", api_key_env="KEY", capabilities=set()
)


class Answer(Output):
    value: int


def request(**changes) -> ModelRequest:
    base = dict(
        step="tasks",
        instructions="Stable instructions",
        context="Course excerpt",
        prompt="Call-specific prompt",
        schema=schema(Answer),
        images=(PageImage("Rendered page 1:", b"\x89PNG-bytes"),),
        validate=parser(Answer),
    )
    return ModelRequest(**{**base, **changes})


async def test_request_layout_tools_and_usage(tmp_path):
    seen = {}

    def respond(messages, info):
        seen["parts"] = messages[-1].parts[-1].content
        seen["instructions"] = messages[-1].instructions
        seen["tools"] = info.function_tools
        return ModelResponse(parts=[TextPart(json.dumps({"value": 3}))])

    recorder = ModelUsageRecorder(tmp_path)
    client = NativeIngestModel(SETTINGS, recorder, model=FunctionModel(respond))
    reply = await client.complete(request())
    assert reply.output == {"value": 3} and reply.input_tokens > 0
    parts = seen["parts"]
    assert parts[0] == "Course excerpt" and isinstance(parts[1], CachePoint)
    assert parts[2] == "Call-specific prompt" and parts[3] == "Rendered page 1:"
    assert isinstance(parts[4], BinaryContent) and parts[4].media_type == "image/png"
    assert seen["instructions"] == "Stable instructions" and seen["tools"] == []
    rows = [json.loads(line) for line in (tmp_path / "model-usage.jsonl").read_text().splitlines()]
    assert rows[-1]["stage"] == "ingest.tasks" and "Course excerpt" not in json.dumps(rows)


async def test_invalid_output_retries_then_fails_clearly(tmp_path):
    def respond(messages, info):
        return ModelResponse(parts=[TextPart(json.dumps({"value": -1}))])

    def reject(output):
        raise ValueError("value must be positive")

    client = NativeIngestModel(SETTINGS, ModelUsageRecorder(tmp_path), model=FunctionModel(respond))
    with pytest.raises(ModelExecutionError, match="ingest.tasks"):
        await client.complete(request(validate=reject))
