"""Transport tests of the native study models with pydantic-ai test models (no network)."""

from __future__ import annotations

import json

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from lecturepilot.core.models import ProviderCapability, ProviderSettings
from lecturepilot.llm.model_usage import ModelUsageRecorder
from lecturepilot.study_api.model_seam import (
    NativeStructuredModel,
    NativeTutorModel,
    StudyCall,
    TutorCall,
    TutorTools,
)

SETTINGS = ProviderSettings(
    provider="anthropic",
    model="anthropic/claude-sonnet-5-5",
    api_key_env="ANTHROPIC_API_KEY",
    capabilities={ProviderCapability.CHAT, ProviderCapability.STRUCTURED_JSON},
)


async def test_structured_call_returns_validated_output(tmp_path):
    def reply(messages, info: AgentInfo):
        tool = info.output_tools[0].name if info.output_tools else None
        payload = {"answer": "ok"}
        if tool:
            return ModelResponse(parts=[ToolCallPart(tool, payload)])
        return ModelResponse(parts=[TextPart(json.dumps(payload))])

    model = NativeStructuredModel(
        ModelUsageRecorder(tmp_path), model=FunctionModel(reply), settings=SETTINGS
    )
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
        "additionalProperties": False,
    }
    result = await model.complete(
        StudyCall(stage="study.test", instructions="i", context="c", prompt="p", schema=schema)
    )
    assert result.output == {"answer": "ok"} and result.model == SETTINGS.model
    assert (tmp_path / "model-usage.jsonl").read_text().count("study.test") >= 1


async def test_tutor_stream_runs_tools_and_streams_text(tmp_path):
    async def stream(messages, info: AgentInfo):
        if len(messages) == 1:
            yield {0: DeltaToolCall(name="read_page", json_args='{"material_digest":"d","page":2}')}
            return
        for chunk in ("Look at ", "page 2."):
            yield chunk

    reads = []
    tools = TutorTools(read_page=lambda d, p: reads.append((d, p)) or "page text", search=list)
    model = NativeTutorModel(
        ModelUsageRecorder(tmp_path), model=FunctionModel(stream_function=stream), settings=SETTINGS
    )
    call = TutorCall(instructions="i", context="", history=[], message="hi", tools=tools)
    events = [event async for event in model.stream(call)]
    assert reads == [("d", 2)]
    assert {"type": "activity", "tool": "read_page"} in events
    assert "".join(e["text"] for e in events if e["type"] == "delta") == "Look at page 2."
    assert events[-1] == {"type": "final", "text": "Look at page 2."}
