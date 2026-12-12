from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class UserMemoryContext(BaseModel):
    global_notes: str = Field(default="", max_length=4000)
    course_notes: str = Field(default="", max_length=4000)
    preferences: dict[str, Any] = Field(default_factory=dict)


class AgentConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8_000)
