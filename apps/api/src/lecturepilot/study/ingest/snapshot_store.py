"""Atomically publish concepts, item content and metadata together in revision.json.

Materials remain independently updatable so a new seal takes effect during a build.
Version 1 courses keep their separate files, ignored after the first version 2 commit.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from lecturepilot.core.durable_files import assert_single_link_regular, atomic_write_json
from lecturepilot.study.ingest.paths import KnowledgePaths, require_item_id
from lecturepilot.study.ingest.records import MaterialsFile
from lecturepilot.study.knowledge import Item, KnowledgeSnapshot


def _read(path: Path) -> bytes:
    assert_single_link_regular(path)
    return path.read_bytes()


def read_materials(paths: KnowledgePaths) -> MaterialsFile:
    try:
        return MaterialsFile.model_validate_json(_read(paths.materials))
    except (OSError, ValueError):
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
    _check_identity(paths, snapshot)
    write_materials(paths, materials)
    atomic_write_json(
        paths.revision,
        {
            "schema_version": 2,
            "built_at": datetime.now(UTC).isoformat(),
            "prompt_versions": versions,
            "concept_notes": concept_notes,
            **snapshot.model_dump(mode="json", exclude={"materials"}),
        },
    )


def _check_identity(paths: KnowledgePaths, snapshot: KnowledgeSnapshot) -> None:
    if snapshot.course_id != paths.course_id:
        raise ValueError("Knowledge belongs to a different course.")
    for item in [*snapshot.items, *snapshot.item_history]:
        require_item_id(item.id)


def read_snapshot(paths: KnowledgePaths) -> KnowledgeSnapshot | None:
    try:
        revision = json.loads(_read(paths.revision))
        if revision["schema_version"] == 1:
            revision = _legacy_revision(paths, revision)
        elif revision["schema_version"] != 2:
            return None
        # Never treat an unreadable material list as an unsealed course.
        materials = MaterialsFile.model_validate_json(_read(paths.materials))
        snapshot = KnowledgeSnapshot(
            course_id=revision["course_id"],
            revision=revision["revision"],
            materials=materials.materials,
            concepts=revision["concepts"],
            items=revision["items"],
            item_history=revision["item_history"],
        )
        _check_identity(paths, snapshot)
        return snapshot
    except (OSError, ValueError, KeyError, TypeError):
        return None


def read_concept_notes(paths: KnowledgePaths) -> dict:
    try:
        revision = json.loads(_read(paths.revision))
        if revision["schema_version"] == 1:
            notes = _legacy_concepts(paths, revision)
        elif revision["schema_version"] == 2:
            notes = revision["concept_notes"]
        else:
            return {}
        return {k: notes[k] for k in ("quarantined_edges", "rejected_anchors") if k in notes}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _legacy_concepts(paths: KnowledgePaths, revision: dict) -> dict:
    concepts = json.loads(_read(paths.concepts))
    if concepts["revision"] != revision["revision"]:
        raise ValueError("Uncommitted concept revision.")
    return concepts


def _legacy_revision(paths: KnowledgePaths, revision: dict) -> dict:
    def item_at(item_id: str, rev: int, *, historical: bool = False) -> Item:
        if not historical:
            item = Item.model_validate_json(_read(paths.item(item_id)))
            if (item.id, item.revision) == (item_id, rev):
                return item
        item = Item.model_validate_json(_read(paths.item_history(item_id, rev)))
        if (item.id, item.revision) != (item_id, rev):
            raise ValueError("Item does not match the committed revision.")
        return item

    if not isinstance(revision["items"], dict):
        raise ValueError("Invalid item index.")
    return {
        **revision,
        "concepts": _legacy_concepts(paths, revision)["concepts"],
        "items": [item_at(i, rev) for i, rev in revision["items"].items()],
        "item_history": [item_at(i, rev, historical=True) for i, rev in revision["history"]],
    }
