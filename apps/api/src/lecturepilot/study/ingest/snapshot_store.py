"""Persist and read the versioned knowledge snapshot with atomic file writes.

Write order: items, superseded item revisions, concepts, materials, then `revision.json` last
as the commit point. Readers follow `revision.json`, so a crash mid-write leaves the previous
revision readable. Stale item files are removed only after the commit.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from pydantic import ValidationError

from lecturepilot.core.durable_files import atomic_write_json
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import MaterialsFile
from lecturepilot.study.knowledge import Concept, Item, KnowledgeSnapshot


def read_materials(paths: KnowledgePaths) -> MaterialsFile:
    try:
        return MaterialsFile.model_validate_json(paths.materials.read_bytes())
    except (OSError, ValidationError):
        return MaterialsFile()


def write_materials(paths: KnowledgePaths, materials: MaterialsFile) -> None:
    atomic_write_json(paths.materials, materials.model_dump(mode="json"))


def write_snapshot(
    paths: KnowledgePaths,
    snapshot: KnowledgeSnapshot,
    materials: MaterialsFile,
    concept_notes: dict,
    versions: dict[str, str],
) -> None:
    for item in snapshot.items:
        atomic_write_json(paths.item(item.id), item.model_dump(mode="json"))
    for item in snapshot.item_history:
        path = paths.item_history(item.id, item.revision)
        if not path.exists():
            atomic_write_json(path, item.model_dump(mode="json"))
    atomic_write_json(
        paths.concepts,
        {
            "schema_version": 1,
            "revision": snapshot.revision,
            "concepts": [c.model_dump(mode="json") for c in snapshot.concepts],
            **concept_notes,
        },
    )
    write_materials(paths, materials)
    atomic_write_json(
        paths.revision,
        {
            "schema_version": 1,
            "course_id": snapshot.course_id,
            "revision": snapshot.revision,
            "built_at": datetime.now(UTC).isoformat(),
            "items": {i.id: i.revision for i in snapshot.items},
            "history": [[i.id, i.revision] for i in snapshot.item_history],
            "prompt_versions": versions,
        },
    )
    live = {paths.item(i.id).name for i in snapshot.items}
    for stale in paths.items_dir.glob("*.json"):
        if stale.name not in live:
            stale.unlink(missing_ok=True)


def read_snapshot(paths: KnowledgePaths) -> KnowledgeSnapshot | None:
    try:
        revision = json.loads(paths.revision.read_text(encoding="utf-8"))
        concepts = json.loads(paths.concepts.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if concepts.get("revision") != revision["revision"]:
        return None  # a writer is between its concept and revision commits
    try:
        items = [_item(paths, item_id, rev) for item_id, rev in revision["items"].items()]
        history = [
            Item.model_validate_json(paths.item_history(item_id, rev).read_bytes())
            for item_id, rev in revision["history"]
        ]
        return KnowledgeSnapshot(
            course_id=revision["course_id"],
            revision=revision["revision"],
            materials=read_materials(paths).materials,
            concepts=[Concept.model_validate(c) for c in concepts["concepts"]],
            items=items,
            item_history=history,
        )
    except (OSError, ValueError, KeyError):
        return None


def read_concept_notes(paths: KnowledgePaths) -> dict:
    try:
        notes = json.loads(paths.concepts.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in notes.items() if k in {"quarantined_edges", "rejected_anchors"}}


def _item(paths: KnowledgePaths, item_id: str, revision: int) -> Item:
    item = Item.model_validate_json(paths.item(item_id).read_bytes())
    if item.revision == revision:
        return item
    return Item.model_validate_json(paths.item_history(item_id, revision).read_bytes())
