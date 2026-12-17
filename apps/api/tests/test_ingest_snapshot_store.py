"""Interrupted commits, existing courses and cache invalidation."""

import json
import os

import pytest

from lecturepilot.core.durable_files import atomic_write_json
from lecturepilot.study.ingest import snapshot_store
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.snapshot_store import (
    read_concept_notes,
    read_snapshot,
    write_materials,
    write_snapshot,
)
from lecturepilot.study_api import store
from ingest_helpers import make_course
from study_api_support import snapshot


def _write_legacy(paths, knowledge, materials, notes):
    write_materials(paths, materials)
    for item in knowledge.items:
        atomic_write_json(paths.item(item.id), item.model_dump(mode="json"))
    for item in knowledge.item_history:
        atomic_write_json(paths.item_history(item.id, item.revision), item.model_dump(mode="json"))
    atomic_write_json(
        paths.concepts,
        {
            "schema_version": 1,
            "revision": knowledge.revision,
            "concepts": [c.model_dump(mode="json") for c in knowledge.concepts],
            **notes,
        },
    )
    atomic_write_json(
        paths.revision,
        {
            "schema_version": 1,
            "course_id": knowledge.course_id,
            "revision": knowledge.revision,
            "items": {item.id: item.revision for item in knowledge.items},
            "history": [[i.id, i.revision] for i in knowledge.item_history],
        },
    )


@pytest.mark.parametrize("legacy", [True, False])
def test_interrupted_commit_preserves_graph_notes_items_and_history(tmp_path, monkeypatch, legacy):
    paths = KnowledgePaths(*make_course(tmp_path))
    original, materials = snapshot(paths.course_id, sealed=True)
    old = original.items[0]
    active = old.model_copy(update={"revision": 2, "stem": "Updated question"})
    original = original.model_copy(
        update={"items": [active, *original.items[1:]], "item_history": [old]}
    )
    notes = {"rejected_anchors": ["old"]}
    if legacy:
        _write_legacy(paths, original, materials, notes)
    else:
        write_snapshot(paths, original, materials, notes, {})
    before = read_snapshot(paths)
    assert before == original
    changed = original.model_copy(deep=True, update={"revision": "k2"})
    changed.concepts[0] = changed.concepts[0].model_copy(update={"title": "Renamed"})
    changed.items[0] = changed.items[0].model_copy(update={"status": "flagged"})
    changed.item_history[0] = old.model_copy(update={"concept_ids": ["c-conv"]})

    def interrupted(path, value):
        if path == paths.revision:
            raise OSError("interrupted")
        atomic_write_json(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(snapshot_store, "atomic_write_json", interrupted)
        with pytest.raises(OSError, match="interrupted"):
            write_snapshot(paths, changed, materials, {}, {})
    assert read_snapshot(paths) == before
    assert read_concept_notes(paths) == notes
    write_snapshot(paths, changed, materials, {}, {})
    assert read_snapshot(paths) == changed and read_concept_notes(paths) == {}
    assert paths.revision.stat().st_mode & 0o777 == 0o600
    assert json.loads(paths.revision.read_text())["schema_version"] == 2


def test_material_updates_invalidate_cached_snapshot_even_with_same_size_and_mtime(tmp_path):
    paths = KnowledgePaths(*make_course(tmp_path))
    knowledge, materials = snapshot(paths.course_id)
    write_snapshot(paths, knowledge, materials, {}, {})
    reader = store.StudyStore(paths.layout, "owner", "s")
    assert reader.snapshot(paths.course_id) == knowledge
    before = paths.materials.stat()
    materials.materials[0] = materials.materials[0].model_copy(update={"role": "script"})
    write_materials(paths, materials)
    os.utime(paths.materials, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert reader.snapshot(paths.course_id).materials[0].role == "script"
    materials.materials[0] = materials.materials[0].model_copy(update={"sealed": True})
    write_materials(paths, materials)
    assert reader.snapshot(paths.course_id) is None


def test_failed_snapshot_read_is_not_cached(tmp_path, monkeypatch):
    paths = KnowledgePaths(*make_course(tmp_path))
    knowledge, materials = snapshot(paths.course_id)
    write_snapshot(paths, knowledge, materials, {}, {})
    reader = store.StudyStore(paths.layout, "owner", "s")
    with monkeypatch.context() as patch:
        patch.setattr(store, "read_snapshot", lambda _: None)
        assert reader.snapshot(paths.course_id) is None
    assert reader.snapshot(paths.course_id) == knowledge


def test_invalid_materials_do_not_silently_remove_seals(tmp_path):
    paths = KnowledgePaths(*make_course(tmp_path))
    knowledge, materials = snapshot(paths.course_id, sealed=True)
    write_snapshot(paths, knowledge, materials, {}, {})
    paths.materials.write_text("{")
    assert read_snapshot(paths) is None


def test_copied_or_linked_revisions_are_not_accepted(tmp_path):
    paths = KnowledgePaths(*make_course(tmp_path))
    other = KnowledgePaths(*make_course(tmp_path))
    knowledge, materials = snapshot(paths.course_id, sealed=True)
    write_snapshot(paths, knowledge, materials, {}, {})
    write_materials(other, materials)
    other.revision.write_bytes(paths.revision.read_bytes())
    assert read_snapshot(other) is None
    paths.revision.unlink()
    paths.revision.symlink_to(other.revision)
    assert read_snapshot(paths) is None


def test_course_locks_are_scoped_to_workspace(tmp_path):
    left = store.StudyStore(store.StorageLayout(tmp_path / "left"), "owner", "s")
    right = store.StudyStore(store.StorageLayout(tmp_path / "right"), "owner", "s")
    lock = left.lock("course")
    assert left.lock("course") is lock
    assert right.lock("course") is not lock


def test_deletion_evicts_the_private_snapshot(client):
    from study_api_support import seed

    course = seed(client)
    reader = store.StudyStore(client.app.state.layout, "owner", "s")
    key = str(reader.knowledge_paths(course).root)
    assert reader.snapshot(course) and key in store._SNAPSHOTS
    assert client.delete(f"/courses/{course}").is_success
    assert key not in store._SNAPSHOTS
