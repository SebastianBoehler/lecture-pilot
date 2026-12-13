"""Global study settings (`settings.json`): IANA timezone and the daily study budget.

The timezone defaults to the host zone, so day boundaries are right before the client sends
its own. Per-course minutes are owned by the `set_course_minutes` override (event log); the
course record's `daily_minutes` remains a pin set at course creation.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

from lecturepilot.core.durable_files import atomic_write_json, exclusive_file_lock
from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.study_api.paths import settings_path

DEFAULT_DAILY_MINUTES = 60


def valid_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError(f"Unknown IANA timezone: {name}") from error
    return name


def host_timezone() -> str:
    """The host's IANA zone from TZ or /etc/localtime, else UTC."""
    candidates = [os.getenv("TZ", "").lstrip(":")]
    try:
        target = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in target:
            candidates.append(target.split("zoneinfo/", 1)[1])
    except OSError:
        pass
    for name in candidates:
        if name:
            try:
                return valid_timezone(name)
            except ValueError:
                continue
    return "UTC"


class StudySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    daily_minutes: int = Field(default=DEFAULT_DAILY_MINUTES, ge=0, le=1440, strict=True)
    timezone: str = Field(default_factory=host_timezone)

    _tz = field_validator("timezone")(valid_timezone)


def read_settings(layout: StorageLayout) -> StudySettings:
    path = settings_path(layout)
    if not path.is_file() or path.is_symlink():
        return StudySettings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return StudySettings()
    study = data.get("study") if isinstance(data, dict) else None
    try:
        return StudySettings.model_validate(study or {})
    except ValueError:
        return StudySettings()


def write_settings(layout: StorageLayout, settings: StudySettings) -> StudySettings:
    path: Path = settings_path(layout)
    with exclusive_file_lock(path):
        data: dict = {}
        if path.is_file() and not path.is_symlink():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                data = loaded if isinstance(loaded, dict) else {}
            except (OSError, ValueError):
                data = {}
        data["study"] = settings.model_dump(mode="json")
        atomic_write_json(path, data)
    return settings
