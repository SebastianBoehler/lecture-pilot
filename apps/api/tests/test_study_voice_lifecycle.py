"""Voice call lifecycle: teardown, hang-up confirmation, one live call, stopped turns stay
stopped, only played speech joins the history, and the cost estimate."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from lecturepilot.llm.realtime import RealtimeError
from lecturepilot.study_api import canvas_channel
from lecturepilot.study_api.paths import StudyPaths
from study_api_support import FakeStructured, FakeTutor, seed, use_models
from voice_support import USAGE, call_of, feed, open_call, published, response_done, tool_call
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


def test_a_failed_history_save_still_ends_and_hangs_up(study, monkeypatch):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    call = call_of(client, vid)
    unplayed = {"type": "response.output_audio_transcript.done", "item_id": "a1",
                "transcript": "Hello."}  # fmt: skip
    feed(client, fake, unplayed)  # saved only at the end, as "[interrupted]"

    def broken(turns):
        raise OSError("disk full")

    monkeypatch.setattr(call, "_save", broken)
    assert client.delete(voice_url(course_id, vid)).json() == {"ended": "hangup"}
    assert fake.hung_up == ["rtc_test1"] and fake.sideband.closed
    assert published(client, vid, "ended")[0]["reason"] == "hangup"


def test_an_unconfirmed_hangup_is_reported_and_retried(study):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    original, attempts = fake.hangup, []

    async def flaky(call_id):
        attempts.append(call_id)
        if len(attempts) == 1:
            raise RealtimeError("Could not confirm the hang-up.", 500)
        await original(call_id)

    fake.hangup = flaky
    assert client.delete(voice_url(course_id, vid)).status_code == 502
    assert call_of(client, vid).ended == "hangup" and fake.sideband.closed
    assert client.delete(voice_url(course_id, vid)).json() == {"ended": "hangup"}
    assert fake.hung_up == ["rtc_test1"] and len(attempts) == 2


def test_concurrent_calls_leave_exactly_one_live(study):
    client, course_id, fake = study
    open_call(client, course_id, concept_id="c-ft")
    original = fake.create_call

    async def slow(offer, session):
        await asyncio.sleep(0.1)  # both requests are in flight together
        return await original(offer, session)

    fake.create_call = slow
    hangup = fake.hangup

    async def slow_hangup(call_id):
        await asyncio.sleep(0.05)  # replacing the old call yields to the other request
        await hangup(call_id)

    fake.hangup = slow_hangup
    with ThreadPoolExecutor(2) as pool:
        made = list(pool.map(lambda c: open_call(client, course_id, concept_id=c), ["c-ft"] * 2))
    live = [c for c in client.app.state.study.voice.calls.values() if c.ended is None]
    assert len(live) == 1 and live[0].voice_id in {m["voice_id"] for m in made}


def test_stop_while_a_canvas_ack_is_pending_never_restarts_speech(study):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    plot = {"expression": "x^2", "x_min": -3, "x_max": 3}
    feed(client, fake, {"type": "response.created", "response": {"id": "r1"}})
    feed(client, fake, tool_call("show_plot", plot), response_done("r1", usage=USAGE))
    fake.sideband.sent.clear()
    assert (
        client.post(voice_url(course_id, f"{vid}/ptt"), json={"action": "stop"}).status_code == 200
    )
    settle(client, fake)  # the ack wait (0.3 s) runs out, the tool output is sent
    assert "conversation.item.create" in fake.sideband.types()
    assert "response.create" not in fake.sideband.types()


def test_only_played_speech_joins_the_history(study):
    client, course_id, fake = study
    call = open_call(client, course_id, concept_id="c-ft")
    vid, history_id = call["voice_id"], call["history_id"]
    played = {"type": "response.output_audio_transcript.done", "item_id": "a1",
              "response_id": "r1", "transcript": "Explain it yourself first."}  # fmt: skip
    feed(client, fake, played, response_done("r1", usage=USAGE))
    assert turns(client, course_id, history_id) == []  # not played yet: not saved
    feed(client, fake, {"type": "output_audio_buffer.stopped", "response_id": "r1"})
    assert turns(client, course_id, history_id)[-1]["text"] == "Explain it yourself first."
    unheard = {"type": "response.output_audio_transcript.done", "item_id": "a2",
               "response_id": "r2", "transcript": "The answer is 42."}  # fmt: skip
    partial = {"type": "conversation.item.input_audio_transcription.delta", "item_id": "u3",
               "delta": "I think"}  # fmt: skip
    feed(client, fake, unheard, response_done("r2", status="cancelled", usage=USAGE), partial)
    client.delete(voice_url(course_id, vid))
    saved = turns(client, course_id, history_id)
    assert [t["text"] for t in saved] == ["Explain it yourself first.", "[interrupted]"]
    assert "42" not in json.dumps(saved) and "I think" not in json.dumps(saved)


def test_cost_counts_transcription_and_is_unknown_without_usage(study, tmp_path):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    done = {"type": "conversation.item.input_audio_transcription.completed", "item_id": "u1",
            "transcript": "Hallo", "usage": {"type": "duration", "seconds": 6}}  # fmt: skip
    feed(client, fake, done)
    assert published(client, vid, "usage")[-1]["cost_usd"] == pytest.approx(0.0017)
    rows = [json.loads(line) for line in (tmp_path / "model-usage.jsonl").read_text().splitlines()]
    [row] = [r for r in rows if r.get("model") == "openai/gpt-live-transcribe"]
    assert row["stage"] == "study.voice" and row["estimated_cost_usd"] == pytest.approx(0.0017)
    feed(client, fake, response_done("r1", usage=None))
    assert published(client, vid, "usage")[-1]["cost_usd"] is None


def test_a_drained_buffer_marks_every_earlier_queued_reply_as_played(study):
    client, course_id, fake = study
    call = open_call(client, course_id, concept_id="c-ft")
    first = {"type": "response.output_audio_transcript.done", "item_id": "a1",
             "response_id": "r1", "transcript": "Let me open that slide."}  # fmt: skip
    second = {"type": "response.output_audio_transcript.done", "item_id": "a2",
              "response_id": "r2", "transcript": "Look here: the definition."}  # fmt: skip
    feed(client, fake, first, response_done("r1", usage=USAGE), second)
    feed(client, fake, {"type": "output_audio_buffer.stopped", "response_id": "r2"})
    texts = [t["text"] for t in turns(client, course_id, call["history_id"])]
    assert texts == ["Let me open that slide.", "Look here: the definition."]


def test_a_failed_response_tells_the_learner_why(study):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    failed = response_done("r1", status="failed")
    failed["response"]["status_details"] = {
        "type": "failed",
        "error": {"type": "insufficient_quota", "code": "insufficient_quota"},
    }
    feed(client, fake, failed)
    assert [e["code"] for e in published(client, vid, "notice")] == ["insufficient_quota"]
    assert published(client, vid, "state")[-1]["state"] == "ready"
