"""Voice is course-wide: no unaided open attempt anywhere in the course, and no answer
between commit and reveal, while a call runs."""

import json

import pytest

from lecturepilot.llm.realtime import RealtimeError
from study_api_support import FakeStructured, FakeTutor, seed, use_models
from voice_support import OFFER, call_of, feed, open_call, use_realtime, voice_url


@pytest.fixture
def study(client):
    course_id = seed(client, sealed=True)
    use_models(client, FakeStructured(), FakeTutor())
    return client, course_id, use_realtime(client)


def start(client, course_id, item_id):
    response = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": item_id})
    assert response.status_code in (200, 201), response.text
    return response.json()["attempt_id"]


def assisted(client, course_id, attempt_id) -> bool:
    return client.get(f"/courses/{course_id}/study/attempts/{attempt_id}").json()["assisted"]


def commit(client, course_id, attempt_id, **fields):
    url = f"/courses/{course_id}/study/attempts/{attempt_id}/answer"
    data = {"idempotency_key": "k", **(fields or {"markdown": "F = 1"})}
    assert client.post(url, data=data).is_success


def test_an_unaided_attempt_on_another_topic_refuses_voice(study):
    client, course_id, fake = study
    other = start(client, course_id, "ord-one")  # c-conv; the call is about c-ft
    refused = client.post(voice_url(course_id, "calls"), json={"sdp": OFFER, "concept_id": "c-ft"})
    assert refused.status_code == 409
    assert refused.json()["attempt_ids"] == [other] and "code" not in refused.json()
    # `assisted` alone covers the call's own topic, not a problem elsewhere in the course
    body = {"sdp": OFFER, "concept_id": "c-ft", "assisted": True}
    assert client.post(voice_url(course_id, "calls"), json=body).status_code == 409
    assert fake.created == [] and not assisted(client, course_id, other)
    open_call(client, course_id, concept_id="c-ft", assisted=True, assisted_attempts=[other])
    assert assisted(client, course_id, other)


def test_a_refused_opt_in_records_no_help_on_any_attempt(study):
    client, course_id, fake = study
    mine, other = start(client, course_id, "fr-one"), start(client, course_id, "ord-one")
    body = {"sdp": OFFER, "attempt_id": mine, "assisted": True}
    refused = client.post(voice_url(course_id, "calls"), json=body)
    assert refused.status_code == 409 and refused.json()["attempt_ids"] == sorted([mine, other])
    assert not assisted(client, course_id, mine) and not assisted(client, course_id, other)


def test_every_opt_in_is_recorded_before_the_call_is_created(study):
    client, course_id, fake = study
    mine, other = start(client, course_id, "fr-one"), start(client, course_id, "ord-one")

    async def refuse(offer, session):
        raise RealtimeError("The voice provider refused the call.", 401)

    fake.create_call = refuse
    body = {"sdp": OFFER, "attempt_id": mine, "assisted": True, "assisted_attempts": [other]}
    assert client.post(voice_url(course_id, "calls"), json=body).status_code == 502
    assert assisted(client, course_id, mine) and assisted(client, course_id, other)


def test_an_answer_awaiting_its_reveal_anywhere_refuses_voice(study):
    client, course_id, fake = study
    issued = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": "ord-one"})
    answered, steps = issued.json()["attempt_id"], issued.json()["item"]["ordering_steps"]
    commit(client, course_id, answered, ordering=json.dumps([s["id"] for s in steps]))
    refused = client.post(voice_url(course_id, "calls"), json={"sdp": OFFER, "concept_id": "c-ft"})
    assert refused.status_code == 409 and refused.json()["code"] == "confidence_required"
    assert fake.created == []


def test_a_commit_between_gate_checks_blocks_the_next_turn(study):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    feed(client, fake)
    fake.sideband.sent.clear()
    answered = start(client, course_id, "num-one")  # issued and committed between checks
    commit(client, course_id, answered, numeric="2.5")
    ptt = client.post(voice_url(course_id, f"{vid}/ptt"), json={"action": "down"})
    assert ptt.status_code == 409 and ptt.json()["reason"] == "answer_committed"
    assert "response.create" not in fake.sideband.types()
    assert call_of(client, vid).ended == "answer_committed"


def test_committing_an_assisted_attempt_ends_a_topic_call(study):
    client, course_id, fake = study
    aid = start(client, course_id, "fr-one")
    vid = open_call(client, course_id, concept_id="c-ft", assisted_attempts=[aid])["voice_id"]
    feed(client, fake)
    commit(client, course_id, aid)
    client.portal.call(call_of(client, vid).check)
    assert call_of(client, vid).ended == "answer_committed"


def test_a_same_topic_attempt_issued_after_the_consent_needs_its_own(study):
    client, course_id, fake = study
    first = start(client, course_id, "fr-one")
    body = {"sdp": OFFER, "concept_id": "c-ft"}
    listed = client.post(voice_url(course_id, "calls"), json=body).json()["attempt_ids"]
    assert listed == [first]
    later = start(client, course_id, "fr-two")  # same topic, issued while the consent shows
    retry = {**body, "assisted": True, "assisted_attempts": listed}
    refused = client.post(voice_url(course_id, "calls"), json=retry)
    assert refused.status_code == 409 and refused.json()["attempt_ids"] == sorted([first, later])
    assert not assisted(client, course_id, first) and not assisted(client, course_id, later)
    assert fake.created == []


def test_assisted_covers_only_the_calls_own_attempt(study):
    client, course_id, fake = study
    mine, sibling = start(client, course_id, "fr-one"), start(client, course_id, "fr-two")
    body = {"sdp": OFFER, "attempt_id": mine, "assisted": True}
    refused = client.post(voice_url(course_id, "calls"), json=body)
    assert refused.status_code == 409 and refused.json()["attempt_ids"] == sorted([mine, sibling])
    open_call(client, course_id, attempt_id=mine, assisted=True, assisted_attempts=[sibling])
    assert assisted(client, course_id, mine) and assisted(client, course_id, sibling)


def test_a_commit_and_a_new_attempt_together_report_the_commit(study):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    feed(client, fake)
    start(client, course_id, "fr-one")  # a new attempt in another tab
    answered = start(client, course_id, "num-one")
    commit(client, course_id, answered, numeric="2.5")
    client.portal.call(call_of(client, vid).check)
    assert call_of(client, vid).ended == "answer_committed"
