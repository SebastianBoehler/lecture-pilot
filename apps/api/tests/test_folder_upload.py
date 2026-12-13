from hashlib import sha256
import json

import pytest


def upload(client, url, *parts):
    return client.post(url, files=[("files", part) for part in parts])


def test_folder_reupload_ignores_desktop_junk_and_keeps_other_files(client, course, tmp_path):
    url = course + "/materials"
    parts = [
        ("dir/a.md", b"first"),
        ("dir/.DS_Store", b"junk"),
        ("dir/Thumbs.db", b"junk"),
        ("dir/__MACOSX/notes.md", b"junk"),
        ("dir/._notes.md", b"junk"),
        ("dir/file.zip", b"rejected"),
        ("dir/b.md", b"second"),
    ]
    first = upload(client, url, *parts).json()
    assert [row["status"] for row in first["results"]] == [
        "uploaded",
        "ignored",
        "ignored",
        "ignored",
        "ignored",
        "rejected",
        "uploaded",
    ]
    assert [row["path"] for row in first["results"]] == [name for name, _ in parts]
    assert all(row["error"] is None for row in first["results"] if row["status"] != "rejected")
    source = tmp_path / course.strip("/") / "source"
    target = source / "uploads/dir/a.md"
    index = source / "source-index.json"
    before = target.stat(), index.stat()
    repeated = upload(client, url, *parts).json()
    assert repeated["results"][0]["status"] == "uploaded"
    assert repeated["results"][0]["unchanged"] is True
    assert first["results"][0]["unchanged"] is False
    assert (target.stat(), index.stat()) == before
    changed = upload(client, url, ("dir/a.md", b"other"), ("dir/c.md", b"new")).json()
    assert [item["status"] for item in changed["results"]] == ["uploaded", "uploaded"]
    assert [item["path"] for item in changed["files"]] == ["dir/a.md", "dir/b.md", "dir/c.md"]
    assert target.read_bytes() == b"other"
    assert json.loads(index.read_text())["files"][0]["sha256"] == sha256(b"other").hexdigest()
    assert not list(tmp_path.glob(".upload-*"))


def test_normalized_duplicates_and_deletion(client, course):
    url = course + "/materials"
    path = "cafe\u0301.md"
    rows = upload(client, url, (path, b"text"), ("café.md", b"different")).json()["results"]
    assert [row["status"] for row in rows] == ["uploaded", "rejected"]
    assert "café.md" in rows[1]["error"]
    assert client.delete(url + "/" + path).status_code == 204
    assert client.get(url).json()["files"] == []
    assert "café.md" in client.delete(url + "/" + path).json()["detail"]


@pytest.mark.parametrize("failure", ["promotion", "index"])
def test_failed_disk_flush_restores_replaced_and_new_uploads(
    client, course, tmp_path, monkeypatch, failure
):
    from lecturepilot.core import durable_files, secure_upload

    url = course + "/materials"
    upload(client, url, ("a.md", b"original")).raise_for_status()
    source = tmp_path / course.strip("/") / "source"
    index = source / "source-index.json"
    before = index.read_bytes()
    target = source / "uploads/a.md"
    actual = durable_files.fsync_directory
    failed = False

    def fail_once(directory):
        nonlocal failed
        promoted = (source / "uploads/new/b.md").exists()
        if not failed and promoted and (failure == "promotion" or index.read_bytes() != before):
            failed = True
            raise OSError("flush failure")
        actual(directory)

    monkeypatch.setattr(secure_upload, "fsync_directory", fail_once)
    monkeypatch.setattr(durable_files, "fsync_directory", fail_once)
    response = upload(client, url, ("a.md", b"updated"), ("new/b.md", b"new"))
    assert failed and response.status_code == 500
    assert "new/b.md" in response.json()["detail"]
    assert target.read_bytes() == b"original"
    assert index.read_bytes() == before
    assert not (source / "uploads/new").exists()
    assert client.get(url).json()["files"][0]["status"] == "ready"


def test_bad_replacement_keeps_original_and_accepts_neighbor(client, course, tmp_path):
    url = course + "/materials"
    upload(client, url, ("deck.pdf", b"%PDF-1.6")).raise_for_status()
    response = upload(client, url, ("deck.pdf", b"wrong"), ("new.md", b"valid")).json()
    assert [row["status"] for row in response["results"]] == ["rejected", "uploaded"]
    assert [row["status"] for row in response["files"]] == ["ready", "ready"]
    assert (tmp_path / course.strip("/") / "source/uploads/deck.pdf").read_bytes() == b"%PDF-1.6"


def test_unsafe_course_error_names_requested_file(client, course, tmp_path):
    (tmp_path / course.strip("/") / "source").symlink_to(tmp_path)
    response = upload(client, course + "/materials", ("dir/notes.md", b"notes"))
    assert response.status_code == 400
    assert "dir/notes.md" in response.json()["detail"]
