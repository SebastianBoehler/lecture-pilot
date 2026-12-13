import os
from pathlib import Path

import pytest

from lecturepilot.core.local_workspace import initialize_workspace


def snapshot(root):
    return {path: path.stat().st_mtime_ns for path in root.rglob("*")}


def test_read_requests_never_create_files_or_take_new_lock_files(client, course, tmp_path):
    before = snapshot(tmp_path)
    for endpoint in [
        "/health",
        "/ready",
        "/me/learning-profile",
        "/courses",
        course + "/materials",
    ]:
        client.get(endpoint)
        assert snapshot(tmp_path) == before, endpoint
    assert client.get("/courses/" + "f" * 32 + "/materials").status_code == 404
    assert snapshot(tmp_path) == before


def test_reads_never_hash_or_rewrite_a_stale_index(client, course, tmp_path, monkeypatch):
    url = course + "/materials"
    client.post(url, files={"files": ("notes.md", b"before")}).raise_for_status()
    source = tmp_path / course.strip("/") / "source"
    target = source / "uploads/notes.md"
    target.write_bytes(b"changed")
    before = snapshot(tmp_path)
    monkeypatch.setattr("lecturepilot.sources.source_index._sha256", lambda p: pytest.fail(str(p)))
    assert client.get("/courses").json()[0]["material_count"] == 1
    [file] = client.get(url).json()["files"]
    assert file["status"] == "failed" and "notes.md" in file["error"]
    assert snapshot(tmp_path) == before
    target.unlink()
    [file] = client.get(url).json()["files"]
    assert file["status"] == "failed" and "notes.md" in file["error"]


def test_ready_never_opens_writable_files(client, monkeypatch):
    original = os.open

    def readonly(path, flags, *args, **kwargs):
        assert not flags & (os.O_CREAT | os.O_RDWR | os.O_WRONLY)
        return original(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", readonly)
    assert client.get("/ready").json()["checks"]["workspace"]


@pytest.mark.parametrize("damage", ["metadata", "symlink", "index"])
def test_course_list_isolates_corruption(client, course, tmp_path, damage):
    created = client.post("/courses", json={"title": "Good", "language": "en"})
    root = tmp_path / course.strip("/")
    if damage == "metadata":
        (root / "course.json").write_text("broken")
    elif damage == "symlink":
        (root / "source").symlink_to(tmp_path)
    else:
        (root / "source").mkdir(exist_ok=True)
        (root / "source/source-index.json").write_text("broken")
    before = snapshot(tmp_path)
    rows = {item["id"]: item for item in client.get("/courses").json()}
    assert rows[created.json()["id"]] == created.json()
    assert rows[root.name]["error"]
    assert snapshot(tmp_path) == before


def test_cli_directories_and_desktop_metadata_allow_initialization(tmp_path):
    (tmp_path / "users/cli/cache").mkdir(parents=True)
    (tmp_path / "users/.DS_Store").touch()
    (tmp_path / "Thumbs.db").touch()
    (tmp_path / "model-usage.jsonl").write_text("{}\n")
    (tmp_path / ".model-usage.jsonl.lock").touch()
    initialize_workspace(tmp_path)
    assert (tmp_path / ".standalone").is_file()


def test_symlinks_are_never_harmless(tmp_path):
    (tmp_path / ".DS_Store").symlink_to(Path("missing"))
    with pytest.raises(RuntimeError, match="empty workspace"):
        initialize_workspace(tmp_path)


def test_indexed_course_files_reads_the_saved_snapshot(client, course, tmp_path):
    from lecturepilot.sources.source_index import indexed_course_files

    client.post(course + "/materials", files={"files": ("test.md", b"test")}).raise_for_status()
    (tmp_path / course.strip("/") / "source/uploads/test.md").unlink()
    before = snapshot(tmp_path)
    [stored] = indexed_course_files(layout=client.app.state.layout, course_id=course.split("/")[-1])
    assert stored.path == "test.md" and stored.sha256
    assert snapshot(tmp_path) == before


def test_usage_read_after_restoring_log_does_not_create_lock(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from lecturepilot.app import create_app

    (tmp_path / "model-usage.jsonl").write_text("{}\n")
    monkeypatch.setenv("LECTUREPILOT_WORKSPACE_ROOT", str(tmp_path))
    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 123)) as client:
        before = snapshot(tmp_path)
        assert client.get("/usage").json()["unreadable_rows"] == 1
        assert snapshot(tmp_path) == before
