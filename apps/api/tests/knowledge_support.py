"""Helpers for knowledge route tests over a real (scripted) ingestion."""

from __future__ import annotations

from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.service import IngestionService
from lecturepilot.study.ingest.snapshot_store import read_materials

from ingest_course import (
    FILES,
    REFERENCE_MARK,
    SEALED_EXAM_MARK,
    SEALED_SOLUTION_MARK,
    fake_model,
    write_course,
)
from study_api_support import use_models

MARKS = (SEALED_EXAM_MARK, SEALED_SOLUTION_MARK, REFERENCE_MARK)


def build(client, files=FILES, model=None) -> str:
    course_id = client.post("/courses", json={"title": "Signals", "language": "en"}).json()["id"]
    layout = client.app.state.layout
    write_course(layout, course_id, files)
    model = model or fake_model()
    service = IngestionService(layout, lambda: model, app=client.app)
    client.app.state.ingestion = service
    use_models(client)
    started = client.post(f"/courses/{course_id}/knowledge/ingest")
    assert started.status_code == 202 and started.json()["state"] == "running"
    client.portal.call(service.wait, course_id)
    return course_id


def k(course_id: str, tail: str) -> str:
    return f"/courses/{course_id}/knowledge/{tail}"


def no_private(text: str) -> None:
    assert not any(mark in text for mark in MARKS), text[:400]


def digest_of(client, course_id: str, path: str) -> str:
    materials = read_materials(KnowledgePaths(client.app.state.layout, course_id))
    return next(m.digest for m in materials.materials if m.path == path)
