"""Shared tutor tools: server-side execution on the voice sideband, canvas commands and acks,
refusals (sealed/solution pages, bad quotes, plots), usage logging, and text-stream canvas."""

import json

import pytest

from lecturepilot.study_api import canvas_channel
from study_api_support import FakeStructured, FakeTutor, digest, seed, use_models
from test_study_lesson_routes import generate, lesson_output
from voice_support import USAGE, call_of, feed, open_call, published, response_done, tool_call
from voice_support import use_realtime, voice_url


@pytest.fixture
def study(client, monkeypatch):
    monkeypatch.setattr(canvas_channel, "ACK_SECONDS", 0.3)
    course_id = seed(client, sealed=True)
    use_models(client, FakeStructured({"study.lesson": lesson_output}), FakeTutor())
    return client, course_id, use_realtime(client)


def run_tool(client, fake, name, arguments, call_id="call_1"):
    before = len(fake.sideband.outputs())
    feed(client, fake, tool_call(name, arguments, call_id))
    for _ in range(200):  # the worker thread may still wait for an ack
        if len(fake.sideband.outputs()) > before:
            break
        client.portal.call(fake.sideband.feed)
    return fake.sideband.outputs()[-1]


def test_a_tool_call_runs_server_side_waits_for_the_ack_and_continues(study, tmp_path):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    plot = {"expression": "a/(1+exp(-x))", "x_min": -6, "x_max": 6, "parameters": {"a": 2}}
    feed(client, fake, tool_call("show_plot", plot))
    [event] = published(client, vid, "canvas")
    command = event["command"]
    assert command["type"] == "show_plot" and command["seq"] == 1
    assert command["payload"]["tree"] == ["/", "a", ["+", 1.0, ["exp", ["neg", "x"]]]]
    assert command["payload"]["parameters"] == {"a": 2.0}
    ack = {"command_id": command["id"], "status": "shown"}
    assert client.post(voice_url(course_id, f"{vid}/ack"), json=ack).json() == {"accepted": True}
    assert client.post(voice_url(course_id, f"{vid}/ack"), json=ack).json() == {"accepted": False}
    feed(client, fake, response_done("r1", usage=USAGE))
    [output] = fake.sideband.outputs()
    assert output["visible"] is True
    types = fake.sideband.types()
    assert types.index("conversation.item.create") < len(types) - 1
    assert types[-1] == "response.create"  # the tutor continues after the tool output
    assert [(a["tool"], a["ok"]) for a in published(client, vid, "activity")] == [
        ("show_plot", True)
    ]
    rows = [json.loads(line) for line in (tmp_path / "model-usage.jsonl").read_text().splitlines()]
    [row] = [r for r in rows if r.get("stage") == "study.voice"]
    assert row["model"] == "openai/gpt-realtime-2.1" and row["course_id"] == course_id
    assert row["input_audio_tokens"] == 200 and row["output_audio_tokens"] == 400
    assert row["cached_input_tokens"] == 400
    expected = (400 * 4 + 400 * 0.4 + 200 * 32 + 100 * 24 + 400 * 64) / 1e6
    assert row["estimated_cost_usd"] == pytest.approx(expected)
    assert published(client, vid, "usage")[-1]["cost_usd"] == pytest.approx(expected)


def test_unconfirmed_views_are_not_claimed_visible_and_duplicates_run_once(study):
    client, course_id, fake = study
    open_call(client, course_id, concept_id="c-ft")
    page = {"material_digest": digest("lecture.pdf"), "page": 1}
    output = run_tool(client, fake, "open_page", page)
    assert output["visible"] is False and "do not say" in output["note"]
    feed(client, fake, tool_call("open_page", page))  # same call_id again
    assert len(fake.sideband.outputs()) == 1


@pytest.mark.parametrize("name", ["exam-2025.pdf", "sheet-solution.pdf"])
def test_sealed_and_solution_pages_never_open(study, name):
    client, course_id, fake = study
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    output = run_tool(client, fake, "open_page", {"material_digest": digest(name), "page": 1})
    assert output == {"error": "This page is not available."}
    read = run_tool(client, fake, "read_page", {"material_digest": digest(name), "page": 1}, "c2")
    assert published(client, vid, "canvas") == []
    assert read == {"text": "This page is not available."}
    assert "SECRET" not in json.dumps(call_of(client, vid)._events)


def test_highlight_needs_an_exact_quote_from_a_lesson_block(study):
    client, course_id, fake = study
    assert generate(client, course_id).status_code == 200
    vid = open_call(client, course_id, concept_id="c-ft")["voice_id"]
    outline = fake.session["instructions"]
    assert "[section-1] (section) Idea" in outline and "maps a signal to its spectrum" in outline
    bad = run_tool(client, fake, "highlight", {"block_id": "section-1", "quote": "invented"})
    assert "not in this block" in bad["error"]
    hidden = run_tool(
        client, fake, "highlight", {"block_id": "section-2", "quote": "Only the phase"}, "c2"
    )
    assert "error" in hidden  # a predict_reveal answer is never addressable
    quote = "maps a signal to its spectrum"
    run_tool(client, fake, "highlight", {"block_id": "section-1", "quote": quote}, "c3")
    run_tool(client, fake, "focus", {"target": "section-9"}, "c4")
    run_tool(client, fake, "focus", {"target": "section-2"}, "c5")
    commands = [e["command"] for e in published(client, vid, "canvas")]
    assert [(c["type"], c["seq"]) for c in commands] == [("highlight", 1), ("focus", 2)]
    assert commands[0]["payload"]["quote"] == quote and commands[0]["payload"]["revision"]


def test_invalid_plots_and_navigation_are_refused(study):
    client, course_id, fake = study
    aid = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": "fr-one"})
    open_call(client, course_id, attempt_id=aid.json()["attempt_id"], assisted=True)
    bad = run_tool(client, fake, "show_plot", {"expression": "__import__('os')", "x_min": 0,
                                                "x_max": 1})  # fmt: skip
    assert "Invalid expression" in bad["error"]
    flat = run_tool(client, fake, "show_plot", {"expression": "x", "x_min": 2, "x_max": 1}, "c2")
    assert "x_min" in flat["error"]
    away = run_tool(client, fake, "open_lesson", {"concept_id": "c-conv"}, "c3")
    assert "do not navigate" in away["error"]
    focus = run_tool(client, fake, "focus", {"target": "section-1"}, "c4")
    assert "No lesson" in focus["error"]


def test_text_chat_sends_the_same_canvas_commands_without_waiting(study):
    client, course_id, _ = study

    class Plotter(FakeTutor):
        async def stream(self, call):
            self.calls.append(call)
            names = [s["name"] for s in call.tools.specs()]
            assert "show_plot" in names and "focus" in names
            out = call.tools.run("show_plot", {"expression": "x^2", "x_min": -2, "x_max": 2})
            self.output = json.loads(out)
            yield {"type": "activity", "tool": "show_plot"}
            yield {"type": "final", "text": "Plotted."}

    tutor = Plotter()
    use_models(client, FakeStructured(), tutor)
    response = client.post(
        f"/courses/{course_id}/study/tutor/stream", json={"message": "Plot", "concept_id": "c-ft"}
    )
    lines = [json.loads(line) for line in response.text.splitlines() if line]
    [canvas] = [e for e in lines if e["type"] == "canvas"]
    assert canvas["command"]["payload"]["tree"] == ["^", "x", 2.0]
    assert tutor.output["visible"] == "unconfirmed" and lines[-1]["type"] == "result"
