"""`courses/<id>/areas.json`: generated subject areas plus the owner's renames and moves.

`{status: generating|ready|failed, format, language, concepts_key, generated_at?, model?,
error?, areas:[{id, title, title_source: model|owner, concept_ids}], moves:{concept: area}}`.
Areas are current while the course language and format match and every concept of the
knowledge snapshot has an area; concepts that disappeared (merged away) are ignored. A
regeneration keeps owner titles of areas that come back with the same id and owner moves
into areas that still exist.
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Iterable
from pathlib import Path

from lecturepilot.study_api.store import StudyStore, read_json, write_json

AREAS_FORMAT = 1
_locks: dict[Path, threading.Lock] = {}
_guard = threading.Lock()


def areas_path(store: StudyStore, course_id: str) -> Path:
    return store.paths(course_id).areas


def lock_for(path: Path) -> threading.Lock:
    with _guard:
        return _locks.setdefault(path, threading.Lock())


def read_areas(store: StudyStore, course_id: str) -> dict:
    record = read_json(areas_path(store, course_id))
    return record if isinstance(record, dict) else {}


def concepts_key(concept_ids: Iterable[str], language: str) -> str:
    text = "\n".join([str(AREAS_FORMAT), language, *sorted(concept_ids)])
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def assignment(record: dict) -> dict[str, str]:
    """Concept id -> area id, owner moves first."""
    if record.get("status") != "ready" and not record.get("areas"):
        return {}
    areas = {a["id"] for a in record.get("areas", [])}
    found = {cid: a["id"] for a in record.get("areas", []) for cid in a["concept_ids"]}
    found.update({c: a for c, a in record.get("moves", {}).items() if a in areas})
    return found


def is_current(record: dict, concept_ids: set[str], language: str) -> bool:
    if record.get("format") != AREAS_FORMAT or record.get("language") != language:
        return False
    return record.get("status") == "ready" and concept_ids <= set(assignment(record))


def carry_owner_edits(fresh: list[dict], previous: dict) -> tuple[list[dict], dict]:
    owner_titles = {
        a["id"]: a["title"] for a in previous.get("areas", []) if a.get("title_source") == "owner"
    }
    areas = [
        {
            **area,
            "title": owner_titles.get(area["id"], area["title"]),
            "title_source": "owner" if area["id"] in owner_titles else "model",
        }
        for area in fresh
    ]
    ids = {a["id"] for a in areas}
    moves = {c: a for c, a in previous.get("moves", {}).items() if a in ids}
    return areas, moves


def update(store: StudyStore, course_id: str, change) -> dict:
    """Apply `change(record) -> record` under the file's lock and write it atomically."""
    path = areas_path(store, course_id)
    with lock_for(path):
        record = change(read_areas(store, course_id))
        write_json(path, record)
        return record
