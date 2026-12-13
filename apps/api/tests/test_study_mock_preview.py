"""A mock preview reports size and length without creating, issuing or unsealing anything."""

import json
from datetime import date, timedelta

import pytest

from study_api_support import FakeStructured, grade_all, seed, use_models


@pytest.fixture
def study(client):
    exam = (date.today() + timedelta(days=30)).isoformat()
    course_id = seed(client, sealed=True, exam_date=exam)
    use_models(client, FakeStructured({"study.grade": grade_all(met=False)}))
    return client, course_id


def mocks(course_id: str, tail: str = "") -> str:
    return f"/courses/{course_id}/study/mocks" + (f"/{tail}" if tail else "")


def test_preview_sizes_a_mock_without_creating_it(study):
    client, course_id = study
    body = client.post(mocks(course_id, "preview"), json={"timed": True, "minutes": 45})
    assert body.status_code == 200, body.text
    preview = body.json()
    assert preview["question_count"] > 0 and preview["estimated_minutes"] > 0
    assert preview["minutes"] == 45 and preview["open_mock_id"] is None
    assert not preview["needs_confirmation"]
    assert client.get(mocks(course_id)).json()["mocks"] == []
    created = client.post(mocks(course_id), json={"timed": True, "minutes": 45}).json()
    assert len(created["items"]) == preview["question_count"]


def test_reserved_paper_state_and_preview_never_unseal(study):
    client, course_id = study
    assert client.get(mocks(course_id)).json()["reserved_paper"] == "available"
    preview = client.post(mocks(course_id, "preview"), json={"kind": "sealed", "timed": False})
    assert preview.status_code == 200, preview.text
    assert preview.json()["needs_confirmation"] and preview.json()["question_count"] == 1
    assert "SECRET" not in json.dumps(preview.json())
    body = {"kind": "sealed", "delivery": "paper", "timed": False, "outside_window_ok": True}
    sealed = client.post(mocks(course_id), json=body).json()
    assert client.get(mocks(course_id)).json()["reserved_paper"] == "open"
    again = client.post(mocks(course_id, "preview"), json={"timed": False}).json()
    assert again["open_mock_id"] == sealed["mock_id"]
    client.post(mocks(course_id, f"{sealed['mock_id']}/finish"))
    assert client.get(mocks(course_id)).json()["reserved_paper"] == "used"
    used = client.post(mocks(course_id, "preview"), json={"kind": "sealed", "timed": False})
    assert used.status_code == 409
