from enum import StrEnum
from typing import Literal
from pydantic import BaseModel, Field
from lecturepilot.tutor.agent_context_models import AgentConversationMessage, UserMemoryContext
from lecturepilot.canvas.canvas_models import CanvasDocument, CanvasSection


class ProviderCapability(StrEnum):
    CHAT = "chat"
    TOOL_CALLS = "tool_calls"
    STRUCTURED_JSON = "structured_json"
    LONG_CONTEXT = "long_context"


class CourseMaterialUploadType(BaseModel):
    suffix: str = Field(min_length=2, max_length=20)
    kind: str = Field(min_length=1, max_length=80)
    max_bytes: int = Field(gt=0)


class CanvasState(BaseModel):
    focused_section_id: str | None = None
    active_artifact_id: str | None = None


class CanvasSectionPlacement(BaseModel):
    mode: Literal["after_section", "before_section"] = "after_section"
    section_id: str = Field(min_length=1, max_length=120)


class AgentTurnInput(BaseModel):
    recall: bool = False
    camera_frame: bytes | None = Field(default=None, exclude=True, repr=False)
    user_id: str = Field(min_length=1)
    course_id: str = Field(min_length=1)
    lecture_id: str = Field(min_length=1)
    message: str = Field(min_length=1, max_length=4000)
    model: str | None = Field(default=None, min_length=3, max_length=200)
    canvas_state: CanvasState = Field(default_factory=CanvasState)
    canvas_context: CanvasDocument | None = None
    learner_section_ids: list[str] = Field(default_factory=list)  # Server-read overlay ids.
    user_memory: UserMemoryContext = Field(default_factory=UserMemoryContext)
    locale: Literal["en", "de"] = "en"
    recent_messages: list[AgentConversationMessage] = Field(default_factory=list, max_length=8)


class CanvasCommand(BaseModel):
    type: Literal[
        "focus_section",
        "highlight_span",
        "open_artifact",
        "append_section",
        "update_section",
    ]
    section_id: str | None = None
    span_id: str | None = None
    highlight_text: str | None = Field(default=None, max_length=160)
    artifact_id: str | None = None
    section: CanvasSection | None = None
    placement: CanvasSectionPlacement | None = None


class ProviderSettings(BaseModel):
    provider: str
    model: str
    api_key_env: str
    capabilities: set[ProviderCapability]
