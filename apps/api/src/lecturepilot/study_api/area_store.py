"""`courses/<id>/areas.json`: generated subject areas plus the owner's renames and moves.

`{status: generating|ready|failed, generation, format, language, inputs_key, generated_at?,
model?, error?, areas:[{id, title, title_source: model|owner, concept_ids}],
moves:{concept: area}}`. Areas are current while the course language and format match and
every concept of the knowledge snapshot has an area; concepts that disappeared (merged
away) are ignored. A regeneration keeps owner titles of areas that come back with the same
id and owner moves into areas that still exist. Only the generation that claimed the record
may publish into it.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable

from fastapi import HTTPException

from lecturepilot.study.knowledge import Concept
from lecturepilot.study_api.job_records import (
    RecordUnreadable,
    lock_for,
    read_record,
    write_record,
)
from lecturepilot.study_api.store import StudyStore

AREAS_FORMAT = 1
log = logging.getLogger(__name__)


def read_areas(store: StudyStore, course_id: str) -> dict:
    """For views only: an unreadable file shows no areas (it is never rewritten from {})."""
    paths = store.paths(course_id)
    try:
        return read_record(paths.areas, paths.course_root)
    except RecordUnreadable as error:
        log.warning("areas of %s unreadable: %s", course_id, error)
        return {}


def inputs_key(concepts: Iterable[Concept], language: str) -> str:
    """Fingerprint of what the grouping call sees: ids, titles, summaries and language."""
    rows = sorted(f"{c.id}\t{c.title}\t{c.summary}" for c in concepts)
    text = "\n".join([str(AREAS_FORMAT), language, *rows])
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def assignment(record: dict) -> dict[str, str]:
    """Concept id -> area id, owner moves first (also while a regeneration runs)."""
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
    """Apply `change(record) -> record | None` under the file's lock; None writes nothing."""
    paths = store.paths(course_id)
    with lock_for(paths.areas):
        try:  # owner edits live here: an unreadable file is an error, never a fresh start
            current = read_record(paths.areas, paths.course_root)
        except RecordUnreadable as error:
            raise HTTPException(503, "The subject areas file cannot be read.") from error
        record = change(current)
        if record is not None:
            write_record(paths.areas, record, paths.course_root)
        return record if record is not None else read_record(paths.areas, paths.course_root)
