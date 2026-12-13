"""Voice calls: key check, SDP exchange and session config, gating, turn control, SSE, history."""

import json

import pytest

from lecturepilot.study_api.paths import StudyPaths
from study_api_support import FakeStructured, FakeTutor, seed, use_models
from voice_support import ANSWER, OFFER, call_of, feed, open_call, published, use_realtime
from voice_support import voice_url


@pytest.fixture
def study(client):
    course_id = seed(client, sealed=True)
    tutor = FakeTutor()
    use_models(client, FakeStructured(), tutor)
    return client, course_id, use_realtime(client), tutor


def start(client, course_id, item_id="fr-one"):
    response = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": item_id})
    assert response.status_code in (200, 201), response.text
    return response.json()["attempt_id"]


def test_without_a_key_voice_is_unavailable_and_records_nothing(client, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    course_id = seed(client)
    aid = start(client, course_id)
    status = client.get(voice_url(course_id, "status")).json()
    assert status["available"] is False and "OPENAI_API_KEY" in status["reason"]
    body = {"sdp": OFFER, "attempt_id": aid, "assisted": True}
    refused = client.post(voice_url(course_id, "calls"), json=body)
    assert refused.status_code == 503 and "OPENAI_API_KEY" in refused.json()["detail"]
    attempt = client.get(f"/courses/{course_id}/study/attempts/{aid}").json()
    assert attempt["assisted"] is False


def test_unsupported_voice_model_is_refused(client, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("LECTUREPILOT_VOICE_MODEL", "gpt-realtime")  # shut down 2027-01-20
    course_id = seed(client)
    assert client.get(voice_url(course_id, "status")).json()["available"] is False


def test_call_exchanges_sdp_and_configures_the_session_server_side(study):
    client, course_id, fake, _ = study
    body = open_call(client, course_id, concept_id="c-ft")
    assert body["sdp"] == ANSWER and body["mode"] == "tutor" and body["voice_id"]
    offer, session = fake.created[0]
    assert offer == OFFER
    assert session["model"] == "gpt-realtime-2.1" and session["type"] == "realtime"
    assert session["audio"]["input"]["turn_detection"] is None  # push-to-talk
    assert session["audio"]["input"]["transcription"]["model"] == "gpt-live-transcribe"
    names = [t["name"] for t in session["tools"]]
    assert names == ["search_pages", "read_page", "focus", "highlight", "open_page"] + [
        "show_plot",
        "open_lesson",
    ]
    instructions = session["instructions"]
    assert instructions.index("voice tutor") < instructions.index("Fourier transform")
    assert "SECRET" not in json.dumps(session)
    assert fake.sideband.types()[:1] == ["response.create"]  # the tutor opens


def test_unaided_unanswered_attempt_gets_a_listen_only_call(study):
    client, course_id, fake, _ = study
    aid = start(client, course_id)
    body = open_call(client, course_id, attempt_id=aid)
    assert body["mode"] == "listen"
    session = fake.session
    assert "tools" not in session and "Stem of fr-one" not in session["instructions"]
    assert "SECRET" not in json.dumps(session)
    assert fake.sideband.types() == []  # the listener never opens
    attempt = client.get(f"/courses/{course_id}/study/attempts/{aid}").json()
    assert attempt["assisted"] is False
    client.post(voice_url(course_id, f"{body['voice_id']}/ptt"), json={"action": "down"})
    client.post(voice_url(course_id, f"{body['voice_id']}/ptt"), json={"action": "up"})
    feed(client, fake, {"type": "input_audio_buffer.committed", "item_id": "u1"})
    reply = fake.sideband.sent[-1]
    assert reply["type"] == "response.create" and reply["response"]["tools"] == []


def test_assisted_attempt_call_records_help_and_sees_only_the_stem(study):
    client, course_id, fake, _ = study
    aid = start(client, course_id)
    assert open_call(client, course_id, attempt_id=aid, assisted=True)["mode"] == "tutor"
    instructions = fake.session["instructions"]
    assert "Stem of fr-one" in instructions and "SECRET" not in instructions
    attempt = client.get(f"/courses/{course_id}/study/attempts/{aid}").json()
    assert attempt["assisted"] is True
    tools = [t["name"] for t in fake.session["tools"]]
    assert "open_lesson" in tools  # offered, but refused while the attempt is unanswered


def test_voice_is_gated_like_the_text_tutor(study):
    client, course_id, fake, _ = study
    aid = start(client, course_id)
    by_topic = client.post(voice_url(course_id, "calls"), json={"sdp": OFFER, "concept_id": "c-ft"})
    assert by_topic.status_code == 409 and by_topic.json()["attempt_id"] == aid
    both = {"sdp": OFFER, "concept_id": "c-ft", "attempt_id": aid}
    assert client.post(voice_url(course_id, "calls"), json=both).status_code == 422
    mock = client.post(f"/courses/{course_id}/study/mocks", json={"timed": True, "minutes": 30})
    assert mock.status_code == 201, mock.text
    refused = client.post(voice_url(course_id, "calls"), json={"sdp": OFFER, "attempt_id": aid})
    assert refused.status_code == 409 and refused.json()["mock_id"] == mock.json()["mock_id"]
    assert fake.created == []


def test_push_to_talk_barges_in_and_commits_on_release(study):
    client, course_id, fake, _ = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    ptt = voice_url(course_id, f"{vid}/ptt")
    feed(client, fake, {"type": "response.created", "response": {"id": "r1"}})
    feed(client, fake, {"type": "output_audio_buffer.started"})
    fake.sideband.sent.clear()
    assert client.post(ptt, json={"action": "down"}).status_code == 200
    assert fake.sideband.types() == [
        "response.cancel",
        "output_audio_buffer.clear",
        "input_audio_buffer.clear",
    ]
    fake.sideband.sent.clear()
    client.post(ptt, json={"action": "up"})
    client.post(ptt, json={"action": "up"})  # a repeated release never submits twice
    assert fake.sideband.types() == ["input_audio_buffer.commit"]
    feed(client, fake, {"type": "input_audio_buffer.committed", "item_id": "u1"})
    assert fake.sideband.types()[-1] == "response.create"
    assert client.post(ptt, json={"action": "sideways"}).status_code == 422


def test_turns_join_the_shared_history_and_the_stream_ends_once(study):
    client, course_id, fake, tutor = study
    call = open_call(client, course_id, concept_id="c-ft")
    vid, history_id = call["voice_id"], call["history_id"]
    feed(
        client,
        fake,
        {"type": "conversation.item.added", "item": {"id": "u1", "type": "message",
                                                     "role": "user",
                                                     "content": [{"type": "input_audio"}]}},
        {"type": "conversation.item.input_audio_transcription.delta", "item_id": "u1",
         "delta": "Was ist"},
        {"type": "conversation.item.input_audio_transcription.completed", "item_id": "u1",
         "transcript": "Was ist eine Faltung?"},
        {"type": "response.output_audio_transcript.done", "item_id": "a1",
         "transcript": "Erkläre es zuerst selbst."},
        {"type": "output_audio_buffer.stopped"},
    )  # fmt: skip
    captions = published(client, vid, "caption")
    assert [(c["role"], c["order"], c["final"]) for c in captions] == [
        ("user", 0, False),
        ("user", 0, True),
        ("assistant", 1, True),
    ]
    assert client.delete(voice_url(course_id, vid)).json() == {"ended": "hangup"}
    assert fake.hung_up == ["rtc_test1"] and fake.sideband.closed
    lines = client.get(voice_url(course_id, f"{vid}/events")).text.split("\n\n")
    events = [json.loads(b.split("data: ", 1)[1]) for b in lines if "data: " in b]
    assert events[0]["type"] == "ready" and events[-1]["type"] == "ended"
    assert [e["type"] for e in events].count("ended") == 1
    resumed = client.get(voice_url(course_id, f"{vid}/events"), headers={"Last-Event-ID": "3"})
    assert "id: 3\n" not in resumed.text and "id: 4\n" in resumed.text

    paths = StudyPaths(client.app.state.layout, "local-owner", course_id)
    saved = json.loads(paths.tutor_history(history_id).read_text())
    assert saved["turns"] == [
        {"role": "user", "text": "Was ist eine Faltung?", "modality": "voice"},
        {"role": "assistant", "text": "Erkläre es zuerst selbst.", "modality": "voice"},
    ]
    stream = client.post(
        f"/courses/{course_id}/study/tutor/stream",
        json={"message": "Weiter", "concept_id": "c-ft", "history_id": history_id},
    )
    assert stream.status_code == 200
    assert tutor.calls[-1].history[0] == ("user", "Was ist eine Faltung?")


def test_an_interrupted_reply_keeps_no_unheard_text(study):
    client, course_id, fake, _ = study
    call = open_call(client, course_id, concept_id="c-ft")
    feed(
        client,
        fake,
        {"type": "output_audio_buffer.started"},
        {"type": "response.output_audio_transcript.done", "item_id": "a1",
         "transcript": "A long answer the learner never heard."},
        {"type": "output_audio_buffer.cleared"},
        {"type": "conversation.item.truncated", "item_id": "a1", "audio_end_ms": 300},
    )  # fmt: skip
    last = published(client, call["voice_id"], "caption")[-1]
    assert last["interrupted"] is True and last["text"] == ""
    client.delete(voice_url(course_id, call["voice_id"]))
    paths = StudyPaths(client.app.state.layout, "local-owner", course_id)
    turns = json.loads(paths.tutor_history(call["history_id"]).read_text())["turns"]
    assert turns == [{"role": "assistant", "text": "[interrupted]", "modality": "voice"}]


def test_a_new_unanswered_attempt_on_the_topic_ends_the_call(study):
    client, course_id, fake, _ = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    call = call_of(client, vid)
    client.portal.call(call.check)
    assert call.ended is None
    start(client, course_id)
    client.portal.call(call.check)
    assert call.ended == "attempt_started" and fake.hung_up == ["rtc_test1"]
    gone = client.post(voice_url(course_id, f"{vid}/ptt"), json={"action": "down"})
    assert gone.status_code == 409


def test_a_new_call_replaces_the_active_one(study):
    client, course_id, fake, _ = study
    first = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    open_call(client, course_id, concept_id="c-conv")
    assert call_of(client, first).ended == "replaced" and fake.hung_up == ["rtc_test1"]
    stale = client.get(voice_url(course_id, f"{first}/events")).text
    assert '"reason": "replaced"' in stale
