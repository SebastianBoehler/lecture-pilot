"""Tutor stream gating, recorded help, history binding and in-app citations."""

import json

import httpx
import pytest
from openai import APIStatusError

from study_api_support import FakeStructured, FakeTutor, digest, seed, use_models


@pytest.fixture
def study(client):
    course_id = seed(client, sealed=True)
    tutor = FakeTutor()
    use_models(client, FakeStructured(), tutor)
    return client, course_id, tutor


def ask(client, course_id, **body):
    return client.post(
        f"/courses/{course_id}/study/tutor/stream", json={"message": "Help?", **body}
    )


def events(response) -> list[dict]:
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines() if line]


def start(client, course_id, item_id):
    response = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": item_id})
    assert response.status_code in (200, 201), response.text
    return response.json()["attempt_id"]


def test_concept_chat_streams_with_in_app_citations(study):
    client, course_id, tutor = study
    stream = events(ask(client, course_id, concept_id="c-ft"))
    assert [e["type"] for e in stream] == ["activity", "delta", "result"]
    result = stream[-1]["result"]
    assert result["message"] == tutor.reply
    assert result["citations"] == [
        {
            "material_digest": digest("lecture.pdf"),
            "page": 1,
            "path": "lecture.pdf",
            "excerpt": "lecture.pdf page 1 text",
        }
    ]
    call = tutor.calls[0]
    assert "Fourier transform" in call.context and "SECRET" not in call.context
    assert call.history == []
    follow = events(ask(client, course_id, concept_id="c-ft", history_id=result["history_id"]))
    assert follow[-1]["result"]["history_id"] == result["history_id"]
    assert tutor.calls[1].history == [("user", "Help?"), ("assistant", tutor.reply)]
    rebound = ask(client, course_id, concept_id="c-conv", history_id=result["history_id"])
    assert rebound.status_code == 409


def test_sealed_pages_are_not_readable_by_the_tutor(study):
    client, course_id, _ = study

    class SealedReader(FakeTutor):
        async def stream(self, call):
            self.text = call.tools.read_page(digest("exam-2025.pdf"), 1)
            hits = call.tools.search("exam-2025")
            yield {"type": "final", "text": f"{self.text} {len(hits)}"}

    reader = SealedReader()
    use_models(client, FakeStructured(), reader)
    stream = events(ask(client, course_id))
    assert reader.text == "This page is not available."
    assert stream[-1]["result"]["citations"] == []
    assert "exam-2025.pdf page" not in json.dumps(stream)


def test_tutor_before_commit_counts_as_help(study):
    client, course_id, tutor = study
    aid = start(client, course_id, "fr-one")
    refused = ask(client, course_id, attempt_id=aid)
    assert refused.status_code == 409 and refused.json()["attempt_id"] == aid
    by_topic = ask(client, course_id, concept_id="c-ft")
    assert by_topic.status_code == 409 and by_topic.json()["attempt_id"] == aid

    events(ask(client, course_id, attempt_id=aid, assisted=True))
    context = tutor.calls[0].context
    assert "Stem of fr-one" in context and "SECRET" not in context
    attempt = client.get(f"/courses/{course_id}/study/attempts/{aid}").json()
    assert attempt["assisted"] is True


def test_tutor_waits_for_the_reveal_then_sees_the_reference(study):
    client, course_id, tutor = study
    aid = start(client, course_id, "fr-one")
    base = f"/courses/{course_id}/study/attempts/{aid}"
    client.post(f"{base}/answer", data={"idempotency_key": "k", "markdown": "F = 1"})
    assert ask(client, course_id, attempt_id=aid).status_code == 409
    client.post(f"{base}/confidence", json={"confidence": 2})
    assert ask(client, course_id, attempt_id=aid).status_code == 409
    client.post(f"{base}/reveal")
    events(ask(client, course_id, attempt_id=aid))
    call = tutor.calls[0]
    assert "SECRET worked solution for fr-one" in call.context and "F = 1" not in call.context
    assert "F = 1" in call.private_context  # the learner's answer follows the cache boundary
    assert "Confidence before feedback: 2/4 (unsure)." in call.private_context
    assert "About this learner" in call.private_context and "This topic:" in call.private_context
    assert "About this learner" not in call.context and "Confidence" not in call.context
    assert client.get(base).json()["assisted"] is False


def test_tutor_is_closed_under_exam_conditions(study):
    client, course_id, _ = study
    mock = client.post(f"/courses/{course_id}/study/mocks", json={"timed": True, "minutes": 30})
    assert mock.status_code == 201, mock.text
    refused = ask(client, course_id, concept_id="c-ft")
    assert refused.status_code == 409 and refused.json()["mock_id"] == mock.json()["mock_id"]


def test_model_failure_is_reported_in_band(study):
    client, course_id, _ = study

    class Broken(FakeTutor):
        async def stream(self, call):
            yield {"type": "delta", "text": "Partial"}
            raise RuntimeError("provider down")

    use_models(client, FakeStructured(), Broken())
    stream = events(ask(client, course_id))
    # An unknown failure never leaks its text; a provider failure gets a fixed explanation.
    assert stream[-1] == {"type": "error", "message": "The tutor could not answer. Try again."}

    class OutOfCredits(FakeTutor):
        async def stream(self, call):
            request = httpx.Request("POST", "https://api.example/v1/responses")
            body = {"error": {"code": "credit_balance_exhausted", "message": "RAW-BODY"}}
            response = httpx.Response(429, request=request, json=body)
            raise APIStatusError("RAW-BODY credit_balance_exhausted", response=response, body=body)
            yield {}

    use_models(client, FakeStructured(), OutOfCredits())
    message = events(ask(client, course_id))[-1]["message"]
    assert "credits are exhausted" in message and "RAW-BODY" not in message
