"""Keep polling and set submission reads bounded independently of the number of items."""

import pytest

from lecturepilot.study_api.store import StudyStore
from study_api_support import seed, use_models


@pytest.fixture
def study(client, monkeypatch):
    course_id = seed(client)
    use_models(client)
    reads = []
    events = StudyStore.events

    def counted(store, course):
        reads.append(course)
        return events(store, course)

    monkeypatch.setattr(StudyStore, "events", counted)
    return client, course_id, reads


def test_attempt_poll_only_needs_one_read(study):
    client, course_id, reads = study
    base = f"/courses/{course_id}/study/attempts"
    aid = client.post(base, json={"item_id": "fr-one"}).json()["attempt_id"]
    reads.clear()
    assert client.get(f"{base}/{aid}").status_code == 200
    assert len(reads) == 1


def test_open_worksheet_list_ignores_closed_sheets(study):
    client, course_id, reads = study
    sheet = client.post("/study/today/worksheet", json={"course_id": course_id}).json()
    assert client.post(f"/study/worksheets/{sheet['worksheet_id']}/finish").is_success
    reads.clear()
    assert client.get("/study/worksheets").json() == {"worksheets": []}
    assert not reads


def test_mock_submission_replays_once_per_phase(study):
    client, course_id, reads = study
    base = f"/courses/{course_id}/study/mocks"
    mock = client.post(base, json={"timed": False}).json()
    assert len(mock["items"]) >= 3
    url = f"{base}/{mock['mock_id']}"
    assert client.put(url + "/answers/mcq-one", data={"choice": "A"}).is_success
    reads.clear()
    submitted = client.post(url + "/submit", json={"confidence": {"mcq-one": 3}})
    assert submitted.is_success, submitted.text
    result = next(a for a in submitted.json()["results"] if a["item"]["id"] == "mcq-one")
    assert result["confidence"] == 3 and result["grade"]["grader"] == "deterministic"
    assert len(reads) <= 4  # freeze, close, reconcile and render


@pytest.mark.parametrize("stop_at", ["ConfidenceRated", "ReferenceRevealed"])
def test_interrupted_set_close_continues_at_the_first_missing_event(study, monkeypatch, stop_at):
    client, course_id, _ = study
    base = f"/courses/{course_id}/study/mocks"
    mock = client.post(base, json={"timed": False}).json()
    url = f"{base}/{mock['mock_id']}"
    aid = mock["attempts"]["mcq-one"]
    assert client.put(url + "/answers/mcq-one", data={"choice": "A"}).is_success
    append = StudyStore.append

    def interrupted(store, course, event):
        if type(event).__name__ == stop_at and event.attempt_id == aid:
            raise OSError("interrupted close")
        return append(store, course, event)

    with monkeypatch.context() as patch:
        patch.setattr(StudyStore, "append", interrupted)
        with pytest.raises(OSError, match="interrupted close"):
            client.post(url + "/submit", json={"confidence": {"mcq-one": 3}})
    view = client.get(f"/courses/{course_id}/study/attempts/{aid}").json()
    assert view["confidence"] == 3 and view["reveal"]
    assert client.get(url).json()["state"] == "submitted"
    store = StudyStore(client.app.state.layout, "local-owner", "s")
    history = [
        type(e).__name__ for e in store.events(course_id) if getattr(e, "attempt_id", None) == aid
    ]
    assert history == [
        "ItemIssued",
        "AnswerCommitted",
        "ConfidenceRated",
        "ReferenceRevealed",
        "Graded",
    ]


@pytest.mark.parametrize("kind", ["mock", "worksheet"])
def test_closed_set_poll_without_new_grades_only_replays_once(study, kind):
    client, course_id, reads = study
    if kind == "mock":
        base = f"/courses/{course_id}/study/mocks"
        mock = client.post(base, json={"timed": False}).json()
        url = f"{base}/{mock['mock_id']}"
        assert client.put(url + "/answers/mcq-one", data={"choice": "A"}).is_success
        assert client.post(url + "/submit").is_success
    else:
        sheet = client.post("/study/today/worksheet", json={"course_id": course_id}).json()
        url = f"/study/worksheets/{sheet['worksheet_id']}"
        assert client.post(url + "/finish").is_success
    reads.clear()
    assert client.get(url).is_success
    assert len(reads) == 1
