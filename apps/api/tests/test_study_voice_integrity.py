"""Voice integrity: opt-in before help, any open mock, gate on every turn, the attempt race,
the offer shape and history reuse."""

import threading
import time

import pytest

from lecturepilot.llm.realtime import RealtimeError
from lecturepilot.study_api import voice_gate
from study_api_support import FakeStructured, FakeTutor, seed, use_models
from voice_support import OFFER, call_of, feed, open_call, use_realtime, voice_url


@pytest.fixture
def study(client):
    course_id = seed(client, sealed=True)
    use_models(client, FakeStructured(), FakeTutor())
    return client, course_id, use_realtime(client)


def start(client, course_id, item_id="fr-one"):
    response = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": item_id})
    assert response.status_code in (200, 201), response.text
    return response.json()["attempt_id"]


def mock(client, course_id, timed: bool):
    body = {"timed": timed, "minutes": 30} if timed else {"timed": False}
    created = client.post(f"/courses/{course_id}/study/mocks", json=body)
    assert created.status_code == 201, created.text
    return created.json()["mock_id"]


def test_any_open_mock_refuses_voice_even_an_untimed_one(study):
    client, course_id, fake = study
    mock_id = mock(client, course_id, timed=False)
    refused = client.post(voice_url(course_id, "calls"), json={"sdp": OFFER, "concept_id": "c-ft"})
    assert refused.status_code == 409 and refused.json()["mock_id"] == mock_id
    assert fake.created == []


def test_push_to_talk_after_a_mock_starts_ends_the_call_without_a_reply(study):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    feed(client, fake)  # the opener's gated response.create goes out first
    fake.sideband.sent.clear()
    mock(client, course_id, timed=False)
    refused = client.post(voice_url(course_id, f"{vid}/ptt"), json={"action": "down"})
    assert refused.status_code == 409 and refused.json()["reason"] == "exam_conditions"
    assert "response.create" not in fake.sideband.types()
    assert call_of(client, vid).ended == "exam_conditions" and fake.hung_up == ["rtc_test1"]


def test_a_commit_after_a_mock_starts_never_triggers_a_reply(study):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    call = call_of(client, vid)
    feed(client, fake)
    fake.sideband.sent.clear()
    call.await_commit = True  # the learner released just before the mock opened
    mock(client, course_id, timed=True)
    feed(client, fake, {"type": "input_audio_buffer.committed", "item_id": "u1"})
    assert "response.create" not in fake.sideband.types()
    assert call.ended == "exam_conditions"


def test_an_attempt_issued_while_the_gate_runs_ends_the_call(study, monkeypatch):
    client, course_id, fake = study
    original, other = voice_gate.open_scope, {}

    def racing(*args, **kwargs):
        scope = original(*args, **kwargs)
        tab = threading.Thread(target=lambda: other.update(id=start(client, course_id, "ord-one")))
        tab.start()
        other["tab"] = tab
        time.sleep(0.3)  # another tab issues an attempt between the gate and the snapshot
        return scope

    monkeypatch.setattr(voice_gate, "open_scope", racing)
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    other["tab"].join(5)
    call = call_of(client, vid)
    assert other["id"] not in call.scope.known
    client.portal.call(call.check)
    assert call.ended == "attempt_started"


def test_an_attempt_on_another_topic_issued_during_the_call_ends_it(study):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    start(client, course_id, "ord-one")  # another concept, e.g. in another tab
    ptt = client.post(voice_url(course_id, f"{vid}/ptt"), json={"action": "down"})
    assert ptt.status_code == 409 and ptt.json()["reason"] == "attempt_started"


def test_assisted_opt_in_is_recorded_before_the_call_exists(study):
    client, course_id, fake = study
    aid = start(client, course_id)

    async def refuse(offer, session):
        raise RealtimeError("The voice provider refused the call.", 401)

    fake.create_call = refuse
    body = {"sdp": OFFER, "attempt_id": aid, "assisted": True}
    failed = client.post(voice_url(course_id, "calls"), json=body)
    assert failed.status_code == 502
    assert failed.json() == {"detail": "The voice provider refused the call."}
    attempt = client.get(f"/courses/{course_id}/study/attempts/{aid}").json()
    assert attempt["assisted"] is True  # help was opted into and recorded first


@pytest.mark.parametrize(
    "media",
    [
        "m=audio 9 UDP/TLS/RTP/SAVPF 111\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n",
        "m=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n",
        "m=audio 9 UDP/TLS/RTP/SAVPF 111\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\n",
        "m=video 9 UDP/TLS/RTP/SAVPF 96\r\n",
        "",
    ],
)
def test_offers_with_a_data_channel_or_other_media_are_refused(study, media):
    client, course_id, fake = study
    sdp = "v=0\r\no=- 1 2 IN IP4 127.0.0.1\r\ns=-\r\n" + media
    refused = client.post(voice_url(course_id, "calls"), json={"sdp": sdp, "concept_id": "c-ft"})
    assert refused.status_code == 400 and fake.created == []


def test_a_restart_reuses_the_history_before_any_turn_was_saved(study):
    client, course_id, fake = study
    first = open_call(client, course_id, concept_id="c-ft")
    again = open_call(client, course_id, concept_id="c-ft", history_id=first["history_id"])
    assert again["history_id"] == first["history_id"]
    assert call_of(client, first["voice_id"]).ended == "replaced"
