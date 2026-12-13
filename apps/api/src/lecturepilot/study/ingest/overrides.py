"""Owner overrides: role, seal, item flag, concept rename and merge. Later writes win."""

from __future__ import annotations

from collections.abc import Callable

from pydantic import ValidationError

from lecturepilot.core.durable_files import atomic_write_json, exclusive_file_lock
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import Overrides


def read_overrides(paths: KnowledgePaths) -> Overrides:
    try:
        return Overrides.model_validate_json(paths.overrides.read_bytes())
    except (OSError, ValidationError):
        return Overrides()


def update_overrides(paths: KnowledgePaths, change: Callable[[Overrides], None]) -> Overrides:
    with exclusive_file_lock(paths.overrides):
        overrides = read_overrides(paths)
        change(overrides)
        overrides = Overrides.model_validate(overrides.model_dump())
        atomic_write_json(paths.overrides, overrides.model_dump(mode="json"))
    return overrides
