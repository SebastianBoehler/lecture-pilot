"""Shared strict base model for study records."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

NonEmpty = Annotated[str, StringConstraints(min_length=1)]


class StrictRecord(BaseModel):
    """Immutable, strict, closed record: unknown fields and type coercion are rejected."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


def unique(values: list[str], label: str) -> None:
    seen: set[str] = set()
    for value in values:
        if value in seen:
            raise ValueError(f"duplicate {label}: {value}")
        seen.add(value)
