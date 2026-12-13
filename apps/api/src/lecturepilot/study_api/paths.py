"""Learner-side study files. Storage ids map injectively to paths; nothing comes from a browser
without validation.

```txt
settings.json                                   # timezone, daily minutes (workspace root)
users/<user-key>/study/worksheets/<wid>.json    # cross-course paper sets
users/<user-key>/courses/<cid>/study/
  events.jsonl                                  # the single source of learner truth
  answers/<aid>/{answer.json, <sha256>.png|jpg} # immutable committed answers
  attempts/<aid>.json                           # served help text, grade job, correction
  mocks/<mid>.json, mocks/<mid>/images/<sha>.*  # mock record and autosaved drafts
  pdf/<set-id>/{questions,solutions}.pdf        # compiled paper sheets
  tutor/<history-id>.json                       # tutor turns bound to an attempt/concept
courses/<cid>/lessons/<concept-id>.{md,json}    # generated lesson pages
courses/<cid>/study-cache/hints/<item>@<rev>.json
```
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from lecturepilot.core.storage_layout import StorageLayout

_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,80}$")
_IMAGE = re.compile(r"^[0-9a-f]{64}\.(png|jpg)$")


class BadId(ValueError):
    pass


def require_id(value: str, label: str = "id") -> str:
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise BadId(f"Invalid {label}.")
    return value


def require_image_name(value: str) -> str:
    if not _IMAGE.fullmatch(value):
        raise BadId("Invalid image name.")
    return value


@dataclass(frozen=True)
class StudyPaths:
    layout: StorageLayout
    user_id: str
    course_id: str

    @property
    def root(self) -> Path:
        return self.layout.user_course_root(self.user_id, self.course_id) / "study"

    @property
    def events(self) -> Path:
        return self.root / "events.jsonl"

    def answer_dir(self, attempt_id: str) -> Path:
        return self.root / "answers" / require_id(attempt_id, "attempt id")

    def attempt_meta(self, attempt_id: str) -> Path:
        return self.root / "attempts" / f"{require_id(attempt_id, 'attempt id')}.json"

    def mock(self, mock_id: str) -> Path:
        return self.root / "mocks" / f"{require_id(mock_id, 'mock id')}.json"

    @property
    def mocks_dir(self) -> Path:
        return self.root / "mocks"

    def mock_images(self, mock_id: str) -> Path:
        return self.root / "mocks" / require_id(mock_id, "mock id") / "images"

    def worksheet_images(self, worksheet_id: str) -> Path:
        return self.root / "worksheets" / require_id(worksheet_id, "worksheet id") / "images"

    def pdf_dir(self, set_id: str) -> Path:
        return self.root / "pdf" / require_id(set_id, "sheet id")

    def tutor_history(self, history_id: str) -> Path:
        return self.root / "tutor" / f"{require_id(history_id, 'history id')}.json"

    @property
    def course_root(self) -> Path:
        return self.layout.course_root(self.course_id)

    def lesson(self, concept_id: str) -> Path:
        return self.course_root / "lessons" / f"{require_id(concept_id, 'concept id')}.md"

    def lesson_meta(self, concept_id: str) -> Path:
        return self.course_root / "lessons" / f"{require_id(concept_id, 'concept id')}.json"

    def poster(self, concept_id: str) -> Path:
        name = f"{require_id(concept_id, 'concept id')}.json"
        return self.course_root / "study-cache" / "posters" / name

    @property
    def areas(self) -> Path:
        return self.course_root / "areas.json"

    def hint_cache(self, item_id: str, revision: int, variant: str = "") -> Path:
        """`variant`: a hex digest of the learner context the hints were pitched to."""
        if variant and not re.fullmatch(r"[0-9a-f]{8,64}", variant):
            raise ValueError("A hint variant is a hex digest.")
        suffix = f"~{variant}" if variant else ""
        name = f"{require_id(item_id, 'item id')}@{int(revision)}{suffix}.json"
        return self.course_root / "study-cache" / "hints" / name


def worksheet_path(layout: StorageLayout, user_id: str, worksheet_id: str) -> Path:
    name = f"{require_id(worksheet_id, 'worksheet id')}.json"
    return layout.user_root(user_id) / "study" / "worksheets" / name


def settings_path(layout: StorageLayout) -> Path:
    return layout.root / "settings.json"
