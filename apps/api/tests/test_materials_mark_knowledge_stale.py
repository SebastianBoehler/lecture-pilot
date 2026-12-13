"""Changing materials after a build marks the knowledge base stale (needs another build)."""

from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import IngestStatus
from lecturepilot.study.ingest.status_store import read_status, write_status


def _paths(client, course):
    return KnowledgePaths(client.app.state.layout, course.rsplit("/", 1)[1])


def _built(client, course):
    paths = _paths(client, course)
    write_status(paths, IngestStatus(course_id=paths.course_id, state="succeeded", revision="r1"))
    return paths


def _upload(client, course, name, body):
    return client.post(course + "/materials", files=[("files", (name, body))])


def test_new_upload_after_a_build_marks_knowledge_stale(client, course):
    paths = _built(client, course)
    assert _upload(client, course, "notes.md", b"# Notes").is_success
    assert read_status(paths).stale is True
    assert client.get(course + "/knowledge/status").json()["stale"] is True


def test_identical_reupload_keeps_knowledge_current(client, course):
    assert _upload(client, course, "notes.md", b"# Notes").is_success
    paths = _built(client, course)
    assert _upload(client, course, "notes.md", b"# Notes").is_success
    assert read_status(paths).stale is False


def test_deleting_material_after_a_build_marks_knowledge_stale(client, course):
    assert _upload(client, course, "notes.md", b"# Notes").is_success
    paths = _built(client, course)
    assert client.delete(course + "/materials/notes.md").status_code == 204
    assert read_status(paths).stale is True


def test_upload_before_any_build_writes_no_status(client, course):
    assert _upload(client, course, "notes.md", b"# Notes").is_success
    assert not _paths(client, course).status.exists()
