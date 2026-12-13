"""The demo workspace script builds a course the app loads, replays and serves without models."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lecturepilot.core.local_owner import LocalContext
from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.snapshot_store import read_snapshot
from lecturepilot.study.ingest.status_store import read_status
from lecturepilot.study_api.area_store import is_current, read_areas
from lecturepilot.study_api.lesson_jobs import is_current as lesson_current
from lecturepilot.study_api.lesson_jobs import read_status as lesson_status
from lecturepilot.study_api.store import StudyStore

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import demo_course  # noqa: E402


def test_demo_workspace_loads_and_replays(tmp_path):
    root = tmp_path / "ws"
    course_id = demo_course.build(root, datetime(2026, 12, 13, 9, tzinfo=UTC))
    layout = StorageLayout(root.resolve())
    store = StudyStore(layout, LocalContext().user_id, "test")

    snapshot = read_snapshot(KnowledgePaths(layout, course_id))
    assert snapshot is not None and len(snapshot.concepts) == 11
    assert sum(i.status == "sealed" for i in snapshot.items) == 4
    assert {i.form for i in snapshot.items} >= {"mcq", "numeric", "free_response", "ordering"}
    assert read_status(KnowledgePaths(layout, course_id)).state == "succeeded"
    assert store.course(course_id).exam_date.isoformat() == "2026-12-22"

    state = store.state(course_id, datetime(2026, 12, 13, 9, tzinfo=UTC))
    assert not state.warnings
    states = {cid: track.state for cid, track in state.concepts.items()}
    assert states["c-signals"] == "demonstrated_after_delay"
    assert states["c-fourier-series"] == "relearning"
    assert states["c-convolution"] == "needs_work"
    assert states["c-impulse"] == "supported"
    assert states["c-props"] == "independent_once"
    assert states["c-z"] == "untested"

    language = store.course(course_id).language
    concept_ids = {c.id for c in snapshot.concepts}
    assert is_current(read_areas(store, course_id), concept_ids, language)
    for concept_id in (
        "c-signals",
        "c-convolution",
        "c-fourier-transform",
        "c-sampling",
        "c-props",
    ):
        meta = lesson_status(store, course_id, concept_id)
        assert meta is not None and lesson_current(store, course_id, meta)


def test_demo_refuses_a_non_empty_directory(tmp_path):
    (tmp_path / "keep.txt").write_text("x")
    with pytest.raises(SystemExit):
        demo_course.build(tmp_path)
