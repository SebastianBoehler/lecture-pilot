"""Tutor scope cannot bypass assistance or the confidence/reveal order (B12)."""

import pytest

from study_api_support import FakeStructured, FakeTutor, seed, use_models


@pytest.fixture
def study(client):
    course_id = seed(client)
    use_models(client, FakeStructured(), FakeTutor())
    return client, course_id


def ask(client, course_id, **body):
    url = f"/courses/{course_id}/study/tutor/stream"
    return client.post(url, json={"message": "What is the answer?", **body})


def start(client, course_id, item_id) -> str:
    response = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": item_id})
    assert response.status_code in (200, 201), response.text
    return response.json()["attempt_id"]


def attempt(client, course_id, attempt_id) -> dict:
    return client.get(f"/courses/{course_id}/study/attempts/{attempt_id}").json()


def answer(client, course_id, attempt_id, markdown="F(w) = 1"):
    url = f"/courses/{course_id}/study/attempts/{attempt_id}/answer"
    assert client.post(url, data={"idempotency_key": "k", "markdown": markdown}).is_success


def test_unscoped_chat_counts_as_help_on_an_open_problem(study):
    client, course_id = study
    open_id = start(client, course_id, "fr-one")
    refused = ask(client, course_id)
    assert refused.status_code == 409 and refused.json()["attempt_id"] == open_id
    assert not attempt(client, course_id, open_id)["assisted"]
    assert ask(client, course_id, assisted=True).status_code == 200
    assert attempt(client, course_id, open_id)["assisted"]


def test_a_concept_chat_waits_for_confidence_and_reveal(study):
    client, course_id = study
    answered = start(client, course_id, "fr-one")
    answer(client, course_id, answered)
    early = ask(client, course_id, concept_id="c-ft", assisted=True)
    assert early.status_code == 409 and early.json()["code"] == "confidence_required"
    url = f"/courses/{course_id}/study/attempts/{answered}"
    client.post(f"{url}/confidence", json={"confidence": 2})
    rated = ask(client, course_id, concept_id="c-ft", assisted=True)
    assert rated.status_code == 409 and rated.json()["code"] == "reveal_required"
    client.post(f"{url}/reveal")
    assert ask(client, course_id, concept_id="c-ft").status_code == 200


def test_an_attempt_id_does_not_hide_another_open_problem(study):
    client, course_id = study
    done = start(client, course_id, "fr-one")
    answer(client, course_id, done)
    url = f"/courses/{course_id}/study/attempts/{done}"
    client.post(f"{url}/confidence", json={"confidence": 2})
    client.post(f"{url}/reveal")
    client.post(f"{url}/self-mark", json={"criteria_met": ["k1", "k2"]})
    other = start(client, course_id, "fr-two")  # a second tab, same concept
    mixed = ask(client, course_id, attempt_id=done, concept_id="c-ft")
    assert mixed.status_code == 409 and mixed.json()["attempt_id"] == other
    scoped = ask(client, course_id, attempt_id=done)
    assert scoped.status_code == 409 and scoped.json()["attempt_id"] == other
    assert not attempt(client, course_id, other)["assisted"]


def test_a_rejected_history_records_no_help(study):
    client, course_id = study
    open_id = start(client, course_id, "fr-one")
    bad = ask(client, course_id, attempt_id=open_id, assisted=True, history_id="hmissing")
    assert bad.status_code == 409
    assert not attempt(client, course_id, open_id)["assisted"]


def test_unanswered_worksheet_problems_count_too(study, monkeypatch):
    from lecturepilot.study_api import paper_render

    monkeypatch.setattr(
        paper_render, "compile_pdf", lambda *, source, output: output.write_bytes(b"%PDF")
    )
    client, course_id = study
    sheet = client.post("/study/today/worksheet", json={"course_id": course_id})
    assert sheet.status_code == 201, sheet.text
    refused = ask(client, course_id)  # an untimed set gates nothing, but its problems count
    assert refused.status_code == 409
    assert refused.json()["attempt_id"] in sheet.json()["attempts"].values()
