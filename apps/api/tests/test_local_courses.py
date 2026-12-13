import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from lecturepilot.core.workspace import WorkspacePolicy


def test_courses_and_notes_survive_restart(client, course, tmp_path):
    course_id = course.split("/")[-1]
    expected = dict(
        id=course_id,
        title="Statistics",
        language="en",
        exam_date=None,
        daily_minutes=None,
        exam_notes=None,
        material_count=0,
    )
    assert client.get("/courses").json() == [expected]
    patch = dict(exam_date="2027-01-19", daily_minutes=45, exam_notes="Proofs", language="de")
    assert client.patch(course, json=patch).json() == expected | patch
    assert client.patch(course, json={"exam_date": None}).json()["exam_date"] is None
    assert client.patch(course, json={"title": None}).status_code == 422
    assert client.patch(course, json={"id": "other"}).status_code == 422
    assert client.post("/courses", json={"title": " ", "language": "en"}).status_code == 422
    assert client.post("/courses", json={"title": "Math", "language": "fr"}).status_code == 422
    assert (
        client.post(
            "/courses", json={"title": "Math", "language": "en", "daily_minutes": -1}
        ).status_code
        == 422
    )
    assert client.post("/me/learning-profile", json={"example_interests": "maps"}).is_success
    from lecturepilot.app import create_app
    from fastapi.testclient import TestClient

    with TestClient(
        create_app(), base_url="http://localhost", client=("127.0.0.1", 123)
    ) as restarted:
        assert restarted.get("/courses").json()[0]["daily_minutes"] == 45
        assert (
            restarted.get("/me/learning-profile").json()["preferences"]["example_interests"]
            == "maps"
        )
    assert client.delete("/me/learning-profile/preferences/example_interests").status_code == 204
    assert "example_interests" not in client.get("/me/learning-profile").json()["preferences"]
    assert (tmp_path / "courses" / course_id / "course.json").is_file()
    assert client.delete(course).status_code == 204
    assert client.get("/courses").json() == []
    assert client.delete(course).status_code == 404
    assert client.get(course + "/materials").status_code == 404


def test_folder_upload_index_and_explicit_deletion(client, course, tmp_path):
    url = course + "/materials"
    files = [
        ("files", ("folder/notes.md", b"One", "text/markdown")),
        ("files", ("other/notes.md", b"Two", "text/markdown")),
    ]
    uploaded = client.post(url, files=files)
    assert uploaded.is_success, uploaded.text
    listing = client.get(url).json()
    assert uploaded.json()["files"] == listing["files"]
    assert [r["status"] for r in uploaded.json()["results"]] == ["accepted", "accepted"]
    assert listing["files"] == [
        dict(path=name, kind="markdown", size_bytes=3, status="indexed", error=None)
        for _, (name, *_) in files
    ]
    assert any(t["suffix"] == ".md" and t["max_bytes"] > 0 for t in listing["supported_uploads"])
    source = tmp_path / course.strip("/") / "source"
    index = json.loads((source / "source-index.json").read_text())
    assert index["files"][0]["sha256"] == hashlib.sha256(b"One").hexdigest()
    assert client.get("/courses").json()[0]["material_count"] == 2
    assert client.post(url, files={"files": ("folder/notes.md", b"new")}).is_success
    assert (source / "uploads/folder/notes.md").read_bytes() == b"new"
    assert client.delete(url + "/folder/notes.md").status_code == 204
    assert client.get(url).json()["files"] == listing["files"][1:]
    assert client.delete(url + "/folder/notes.md").status_code == 404


@pytest.mark.parametrize(
    "name,data",
    [
        ("a/../x.md", b"x"),
        (".hidden.md", b"x"),
        ("/x.md", b"x"),
        ("x.exe", b"x"),
        ("x.pdf", b"x"),
        ("x.md", b""),
        ("x.svg", b"<svg>" + b" " * 9000 + b"<script>"),
        ("C:/x.md", b"x"),
        ("a\\x.md", b"x"),
    ],
)
def test_bad_files_do_not_block_valid_siblings(client, course, name, data):
    url = course + "/materials"
    files = [("files", ("valid.md", b"OK")), ("files", (name, data))]
    accepted, rejected = client.post(url, files=files).json()["results"]
    assert accepted["status"] == "accepted"
    assert rejected["status"] == "rejected" and rejected["path"] in rejected["error"]
    assert [f["path"] for f in client.get(url).json()["files"]] == ["valid.md"]


def test_limit_and_conflicts(client, course, monkeypatch):
    monkeypatch.setitem(WorkspacePolicy.allowed_course_material_uploads, ".md", ("markdown", 3))
    url = course + "/materials"
    [result] = client.post(url, files={"files": ("x.md", b"1234")}).json()["results"]
    assert result["status"] == "rejected" and "x.md" in result["error"]

    def upload(_):
        return client.post(url, files={"files": ("x.md", b"123")}).json()["results"][0]["status"]

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(upload, range(2))) == ["accepted", "unchanged"]
    assert client.get("/courses").json()[0]["material_count"] == 1


def test_symlink_parent_cannot_escape(client, course, tmp_path):
    root = tmp_path / course.strip("/") / "source/uploads"
    root.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)
    files = [("files", ("link/a.md", b"x")), ("files", ("safe.md", b"y"))]
    rejected, accepted = client.post(course + "/materials", files=files).json()["results"]
    assert rejected["status"] == "rejected" and "link/a.md" in rejected["error"]
    assert accepted["status"] == "accepted"
    assert not (outside / "a.md").exists()


def test_conflicting_folder_names_reject_only_conflict(client, course):
    url = course + "/materials"
    files = [("files", ("a.md", b"OK")), ("files", ("a.md/b.md", b"conflict"))]
    first, second = client.post(url, files=files).json()["results"]
    assert first["status"] == "accepted" and second["status"] == "rejected"
    assert "a.md/b.md" in second["error"]
    assert len(client.get(url).json()["files"]) == 1


def test_removing_course_includes_its_learner_data_only(client, course):
    from lecturepilot.core.local_owner import request_context

    owner = request_context().user_id
    layout = client.app.state.layout
    key = course.split("/")[-1]
    client.app.state.user_memory_store.remember(
        user_id=owner, course_id=key, lecture_id="first", note="note"
    )
    assert layout.user_course_root(owner, key).exists()
    assert client.delete(course).status_code == 204
    assert not layout.user_course_root(owner, key).exists()
    assert layout.user_memories_dir(owner).exists()


def test_not_found_and_path_aliases_cannot_touch_course(client, course):
    assert client.delete(course + "!").status_code == 404
    assert client.get(course + "/materials").is_success
    assert client.get("/courses/not-real/materials").status_code == 404


def test_clearing_memory_cannot_create_a_missing_course(client):
    response = client.delete("/me/learning-profile/memory", params={"course_id": "bad"})
    assert response.status_code == 404
    assert client.get("/me/learning-profile").json()["courses"] == []


def test_source_directory_cannot_redirect_uploads(client, course, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / course.strip("/") / "source").symlink_to(outside, target_is_directory=True)
    response = client.post(course + "/materials", files={"files": ("a.md", b"data")})
    assert response.status_code == 400
    assert not list(outside.iterdir())


def test_created_courses_have_stable_order_after_edits(client, monkeypatch):
    from uuid import UUID

    ids = iter([UUID(int=2), UUID(int=1)])
    monkeypatch.setattr("lecturepilot.courses.course_store.uuid4", lambda: next(ids))
    created = []
    for title in ["Statistics", "Algebra"]:
        response = client.post("/courses", json={"title": title, "language": "en"})
        assert response.status_code == 201
        created.append(response.json()["id"])
    client.patch("/courses/" + created[0], json={"title": "Probability"}).raise_for_status()
    assert [row["id"] for row in client.get("/courses").json()] == created
