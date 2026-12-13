"""Strict provider schemas drop pydantic metadata keys, never properties with the same name."""

from pydantic import BaseModel

from lecturepilot.llm.provider_json_schema import provider_json_schema


class Anchor(BaseModel):
    page: int
    default: str


class Candidate(BaseModel):
    title: str
    summary: str
    anchors: list[Anchor]
    note: str | None = None


def test_fields_named_title_or_default_survive():
    schema = provider_json_schema(Candidate)
    candidate = schema["properties"]
    assert set(candidate) == {"title", "summary", "anchors", "note"}
    assert schema["required"] == ["title", "summary", "anchors", "note"]
    assert candidate["title"] == {"type": "string"}  # metadata `title` of the field is gone
    anchor = candidate["anchors"]["items"]
    assert set(anchor["properties"]) == {"page", "default"}
    assert anchor["required"] == ["page", "default"]
    assert "title" not in schema and "title" not in anchor
    assert candidate["note"] == {"type": ["string", "null"]}
