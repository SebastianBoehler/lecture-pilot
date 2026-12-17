"""Worksheets answered on screen: drafts, submission, grading and the paper boundary."""

import pytest

from study_api_support import PNG, FakeStructured, grade_all, seed, use_models, wait_grades


@pytest.fixture
def study(client):
    course_id = seed(client)
    fake = FakeStructured({"study.grade": grade_all(met=False)})
    use_models(client, fake)
    return client, course_id, fake


def create(client, course_id, **body):
    created = client.post("/study/today/worksheet", json={"course_id": course_id, **body})
    assert created.status_code == 201, created.text
    return created.json()


def test_a_browser_worksheet_is_answered_on_screen_and_submitted(study):
    client, course_id, fake = study
    sheet = create(client, course_id, delivery="browser")
    wid = sheet["worksheet_id"]
    assert sheet["delivery"] == "browser" and sheet["submitted_at"] is None
    base = f"/study/worksheets/{wid}"
    assert client.post(base + "/finish", json={}).status_code == 409  # not a paper sheet
    item = sheet["items"][0]["id"]
    assert client.put(f"{base}/answers/{item}", data={"choice": "Z"}).status_code == 422
    files = [("images[]", ("w.png", PNG, "image/png"))]
    work = client.put(f"{base}/answers/{item}", data={"markdown": "x = 1"}, files=files)
    assert work.status_code == 200, work.text
    image = work.json()["images"][0]
    assert image.startswith(f"/study/worksheets/{wid}/images/")
    assert client.get(image).status_code == 200
    keep = '["' + image + '"]'
    form = {"markdown": "x = 2", "keep_images": keep, "idempotency_key": "k2"}
    assert client.put(f"{base}/answers/{item}", data=form).json()["markdown"] == "x = 2"
    retry = {"markdown": "stale", "idempotency_key": "k2"}
    assert client.put(f"{base}/answers/{item}", data=retry).json()["markdown"] == "x = 2"
    assert client.get(base).json()["answers"][item]["markdown"] == "x = 2"

    submitted = client.post(base + "/submit", json={"confidence": {item: 3}})
    assert submitted.status_code == 200, submitted.text
    view = submitted.json()
    assert view["state"] == "finished" and view["submitted_at"] == view["finished_at"]
    typed = view["results"][0]
    assert not typed["paper"] and typed["confidence"] == 3 and typed["self_mark"] == "pending"
    assert typed["answer"]["markdown"] == "x = 2" and len(typed["answer"]["images"]) == 1
    assert client.put(f"{base}/answers/{item}", data={"markdown": "y"}).status_code == 409
    again = client.post(base + "/submit", json={})
    assert again.status_code == 200 and again.json()["finished_at"] == view["finished_at"]

    marked = client.post(f"{base}/items/{item}/self-grade", json={"criteria_met": []})
    assert marked.status_code == 200 and marked.json()["self_mark"] == "saved"
    wait_grades(client)
    graded = client.get(f"/courses/{course_id}/study/attempts/{typed['attempt_id']}").json()
    assert graded["grade"]["grader"] == "model" and not graded["grade"]["withheld"]
    grade_call = next(c for c in fake.calls if c.stage == "study.grade")
    assert "x = 2" in grade_call.prompt


def test_unanswered_browser_items_count_as_could_not_start(study):
    client, course_id, _ = study
    sheet = create(client, course_id, delivery="browser")
    view = client.post(f"/study/worksheets/{sheet['worksheet_id']}/submit", json={}).json()
    assert all(r["answer"]["could_not_start"] for r in view["results"])


def test_a_paper_worksheet_takes_no_typed_answers(study):
    client, course_id, _ = study
    sheet = create(client, course_id)
    assert sheet["delivery"] == "paper"
    item = sheet["items"][0]["id"]
    base = f"/study/worksheets/{sheet['worksheet_id']}"
    assert client.put(f"{base}/answers/{item}", data={"markdown": "x"}).status_code == 409
    assert client.post(base + "/submit", json={}).status_code == 409
    finished = client.post(base + "/finish", json={}).json()
    assert all(r["paper"] for r in finished["results"])


def test_worksheet_items_record_what_the_plan_meant_them_to_be(study):
    from lecturepilot.study_api.store import StudyStore

    client, course_id, _ = study
    plan = client.get("/study/today").json()["courses"][0]["entries"]
    planned = {i: e["mode"] for e in plan if e.get("mode") for i in e.get("item_ids", [])}
    sheet = create(client, course_id, delivery="browser")
    store = StudyStore(client.app.state.layout, "local-owner", "test")
    attempts = {a.item_id: a for a in store.state(course_id).attempts}
    for entry in sheet["items"]:
        record = attempts[entry["id"]]
        assert record.mode == "worksheet" and record.entry_mode == planned[entry["id"]]


def test_photo_cannot_amend_a_submitted_browser_worksheet_after_grade_failure(study):
    client, course_id, fake = study
    fake.handlers.pop("study.grade")
    sheet = create(client, course_id, delivery="browser")
    item_id = next(i["id"] for i in sheet["items"] if i["form"] == "free_response")
    base = f"/study/worksheets/{sheet['worksheet_id']}"
    assert client.put(f"{base}/answers/{item_id}", data={"markdown": "x"}).is_success
    assert client.post(base + "/submit").is_success
    wait_grades(client)
    item = f"{base}/items/{item_id}"
    assert client.post(item + "/self-grade", json={"criteria_met": []}).is_success
    files = [("images[]", ("w.png", PNG, "image/png"))]
    assert client.post(item + "/photo", files=files).status_code == 409
    assert not client.get(base).json()["answers"][item_id]["images"]
    assert len(fake.calls) == 1


def test_worksheet_skips_an_item_opened_after_planning(study, monkeypatch):
    from lecturepilot.study_api import worksheets
    from lecturepilot.study_api.worksheet_store import all_worksheets

    client, course_id, _ = study
    plan = worksheets.todays_plan
    opened = []

    def racing(store, timezone):
        result, inputs = plan(store, timezone)
        item_id = next(i for e in result.courses[0].entries for i in e.item_ids)
        opened.append(item_id)
        assert client.post(
            f"/courses/{course_id}/study/attempts", json={"item_id": item_id}
        ).is_success
        return result, inputs

    monkeypatch.setattr(worksheets, "todays_plan", racing)
    response = client.post("/study/today/worksheet", json={"course_id": course_id})
    assert response.status_code in (201, 409)
    for sheet in all_worksheets(client.app.state.layout, "local-owner"):
        assert not sheet.issuing and opened[0] not in sheet.attempts
