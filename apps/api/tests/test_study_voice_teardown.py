"""Reproduced voice sequences: replacement after a failed hang-up, Stop before a tool turn
finishes, speech cleared from the buffer, and responses without a usage breakdown."""

import json

import pytest

from lecturepilot.llm.realtime import RealtimeError
from lecturepilot.llm.realtime_usage import estimate_usd, usage_fields
from lecturepilot.study_api import canvas_channel
from lecturepilot.study_api.paths import StudyPaths
from study_api_support import FakeStructured, FakeTutor, seed, use_models
from voice_support import OFFER, call_of, feed, open_call, published, response_done, tool_call
from voice_support import use_realtime, voice_url


@pytest.fixture
def study(client, monkeypatch):
    monkeypatch.setattr(canvas_channel, "ACK_SECONDS", 0.3)
    course_id = seed(client)
    use_models(client, FakeStructured(), FakeTutor())
    return client, course_id, use_realtime(client)


def turns(client, course_id, history_id):
    paths = StudyPaths(client.app.state.layout, "local-owner", course_id)
    return json.loads(paths.tutor_history(history_id).read_text())["turns"]


def settle(client, fake, rounds=40):
    for _ in range(rounds):
        client.portal.call(fake.sideband.feed)


def said(item_id: str, response_id: str, text: str) -> dict:
    return {"type": "response.output_audio_transcript.done", "item_id": item_id,
            "response_id": response_id, "transcript": text}  # fmt: skip


def test_a_replacement_waits_for_the_old_call_to_be_hung_up(study):
    client, course_id, fake = study
    old = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    refusing, original = [True], fake.hangup

    async def flaky(call_id):
        if refusing[0]:
            raise RealtimeError("Could not confirm the hang-up.", 500)
        await original(call_id)

    fake.hangup = flaky
    body = {"sdp": OFFER, "concept_id": "c-ft"}
    replaced = client.post(voice_url(course_id, "calls"), json=body)
    assert replaced.status_code == 502 and len(fake.created) == 1
    assert call_of(client, old).ended == "replaced" and not call_of(client, old).hung_up
    again = client.post(voice_url(course_id, "calls"), json=body)  # still refused: no new call
    assert again.status_code == 502 and len(fake.created) == 1
    refusing[0] = False
    open_call(client, course_id, concept_id="c-ft")
    assert fake.hung_up == ["rtc_test1"] and len(fake.created) == 2


def test_stop_between_a_tool_call_and_its_response_done_never_restarts_speech(study):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    feed(client, fake)
    plot = {"expression": "x^2", "x_min": -3, "x_max": 3}
    feed(client, fake, tool_call("show_plot", plot))
    stop = client.post(voice_url(course_id, f"{vid}/ptt"), json={"action": "stop"})
    assert stop.status_code == 200
    fake.sideband.sent.clear()
    feed(client, fake, response_done("r1"))  # the provider finished the turn anyway
    settle(client, fake)  # the ack wait runs out, the tool output goes back
    assert "conversation.item.create" in fake.sideband.types()
    assert "response.create" not in fake.sideband.types()


def test_speech_cleared_from_the_buffer_is_never_saved(study):
    client, course_id, fake = study
    call = open_call(client, course_id, concept_id="c-ft")
    vid, history_id = call["voice_id"], call["history_id"]
    feed(client, fake, {"type": "output_audio_buffer.started", "response_id": "r1"})
    feed(client, fake, said("a1", "r1", "The integral is pi."), response_done("r1"))
    client.post(voice_url(course_id, f"{vid}/ptt"), json={"action": "stop"})
    feed(client, fake, {"type": "output_audio_buffer.cleared", "response_id": "r1"})
    cut = [c for c in published(client, vid, "caption") if c["item_id"] == "a1"][-1]
    assert cut["interrupted"] and not cut["played"]
    feed(client, fake, said("a2", "r2", "What do you know?"), response_done("r2"))
    feed(client, fake, {"type": "output_audio_buffer.stopped", "response_id": "r2"})
    played = [c for c in published(client, vid, "caption") if c["item_id"] == "a2"][-1]
    assert played["played"] and played["final"]
    saved = turns(client, course_id, history_id)
    assert [t["text"] for t in saved] == ["[interrupted]", "What do you know?"]
    assert "pi" not in json.dumps(saved)


def test_a_call_ending_marks_unplayed_tutor_captions_interrupted(study):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    feed(client, fake, said("a1", "r1", "Half of this was heard."), response_done("r1"))
    client.delete(voice_url(course_id, vid))
    last = [c for c in published(client, vid, "caption") if c["item_id"] == "a1"][-1]
    assert last["interrupted"] and last["text"] == ""


def test_a_reply_added_before_the_last_one_stopped_is_not_confirmed_by_it(study):
    client, course_id, fake = study
    call = open_call(client, course_id, concept_id="c-ft")
    vid, history_id = call["voice_id"], call["history_id"]
    feed(client, fake, said("a1", "r1", "First reply."), response_done("r1"))
    added = {"type": "conversation.item.added",
             "item": {"id": "a2", "type": "message", "role": "assistant", "content": []}}  # fmt: skip
    feed(client, fake, added, {"type": "output_audio_buffer.stopped", "response_id": "r1"})
    feed(client, fake, said("a2", "r2", "The answer is 42."))
    feed(client, fake, {"type": "output_audio_buffer.cleared", "response_id": "r2"})
    last = [c for c in published(client, vid, "caption") if c["item_id"] == "a2"][-1]
    assert last["interrupted"] and not last["played"] and last["text"] == ""
    client.delete(voice_url(course_id, vid))
    saved = turns(client, course_id, history_id)
    assert [t["text"] for t in saved] == ["First reply.", "[interrupted]"]
    assert "42" not in json.dumps(saved)


def test_a_cancelled_response_cuts_a_reply_not_yet_bound_to_it(study):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    added = {"type": "conversation.item.added",
             "item": {"id": "a1", "type": "message", "role": "assistant", "content": []}}  # fmt: skip
    delta = {"type": "response.output_audio_transcript.delta", "item_id": "a1", "delta": "Half"}
    feed(client, fake, added, delta, response_done("r1", status="cancelled"))
    last = [c for c in published(client, vid, "caption") if c["item_id"] == "a1"][-1]
    assert last["interrupted"] and last["text"] == ""


def test_a_provider_call_left_by_a_failed_attach_blocks_the_next_one(study):
    client, course_id, fake = study
    refusing, original = [True], fake.hangup

    async def broken_attach(call_id):
        raise RealtimeError("Could not attach to the voice call.", 500)

    async def flaky(call_id):
        if refusing[0]:
            raise RealtimeError("Could not confirm the hang-up.", 500)
        await original(call_id)

    attach, fake.attach, fake.hangup = fake.attach, broken_attach, flaky
    body = {"sdp": OFFER, "concept_id": "c-ft"}
    assert client.post(voice_url(course_id, "calls"), json=body).status_code == 502
    fake.attach = attach
    again = client.post(voice_url(course_id, "calls"), json=body)
    assert again.status_code == 502 and len(fake.created) == 1  # rtc_test1 still unconfirmed
    refusing[0] = False
    open_call(client, course_id, concept_id="c-ft")
    assert fake.hung_up == ["rtc_test1"] and len(fake.created) == 2


def test_usage_without_a_breakdown_is_priced_at_the_audio_rate():
    fields = usage_fields({"input_tokens": 100, "output_tokens": 200, "total_tokens": 300})
    cost = estimate_usd("gpt-realtime-2.1", fields)
    assert cost == pytest.approx((100 * 32.0 + 200 * 64.0) / 1_000_000)
    partial = usage_fields(
        {"input_tokens": 100, "output_tokens": 10, "input_token_details": {"text_tokens": 60}}
    )
    expected = (60 * 4.0 + 40 * 32.0 + 10 * 64.0) / 1_000_000
    assert estimate_usd("gpt-realtime-2.1", partial) == pytest.approx(expected)


def test_app_shutdown_ends_live_and_untracked_calls(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from lecturepilot.app import create_app

    monkeypatch.setenv("LECTUREPILOT_WORKSPACE_ROOT", str(tmp_path))
    base = "http://127.0.0.1:5173"
    with TestClient(
        create_app(), base_url=base, headers={"Origin": base}, client=("127.0.0.1", 12345)
    ) as client:
        course_id = seed(client)
        use_models(client)
        fake = use_realtime(client)
        open_call(client, course_id, concept_id="c-ft")
        client.app.state.study.voice.created(fake, "untracked")
    assert fake.sideband.closed
    assert fake.hung_up == ["rtc_test1", "untracked"]
