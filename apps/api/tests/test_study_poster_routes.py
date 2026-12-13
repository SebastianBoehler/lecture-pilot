"""Topic posters on demand: typed, validated visuals with no exercise leaks."""

import json

import pytest

from study_api_support import FakeStructured, seed, use_models

EMPTY = {
    "expression": None, "x_min": None, "x_max": None, "x_label": None, "y_label": None,
    "points": [], "bars": [], "cumulative": None, "nodes": [], "edges": [], "layout": None,
    "events": [], "tex": None,
}  # fmt: skip


def plot(call, **fields):
    return {
        **EMPTY,
        "type": "function_plot",
        "caption": "A decaying curve.",
        "expression": "exp(-x)",
        "x_min": 0,
        "x_max": 4,
        "x_label": "t",
        "y_label": "f(t)",
        **fields,
    }


@pytest.fixture
def study(client):
    course_id = seed(client, sealed=True)
    fake = FakeStructured({"study.poster": plot})
    use_models(client, fake)
    return client, course_id, fake


def url(course_id, concept_id="c-ft", tail=""):
    return f"/courses/{course_id}/posters/{concept_id}" + (f"/{tail}" if tail else "")


def generate(client, course_id, concept_id="c-ft"):
    first = client.get(url(course_id, concept_id))
    assert first.status_code == 202 and first.json() == {"status": "generating"}, first.text
    client.portal.call(client.app.state.study.posters.wait)
    return client.get(url(course_id, concept_id))


def test_poster_is_generated_with_a_parsed_plot_and_no_private_context(study):
    client, course_id, fake = study
    ready = generate(client, course_id)
    assert ready.status_code == 200, ready.text
    body = ready.json()
    assert body["caption"] == "A decaying curve."
    visual = body["visual"]
    assert visual["type"] == "function_plot" and visual["tree"] == ["exp", ["neg", "x"]]
    assert visual["parameters"] == {} and (visual["x_min"], visual["x_max"]) == (0, 4)
    call = fake.calls[0]
    assert "SECRET" not in call.context and "exam-2025" not in call.context
    assert "sheet-solution.pdf" not in call.context and call.tier == "utility"
    assert client.get(url(course_id)).status_code == 200 and len(fake.calls) == 1


@pytest.mark.parametrize(
    "fields",
    [
        {"expression": "a*x"},  # parameters are not allowed on a poster
        {"x_min": 3, "x_max": 1},
        {"caption": "SECRET reference solution text for fr-one with enough length"},
        {"type": "flow", "nodes": [{"id": "a", "label": "A"}], "edges": []},
        {"type": "formula", "tex": "\\href{x}{y}"},
    ],
)
def test_invalid_or_leaking_posters_fail_until_regenerated(study, fields):
    client, course_id, fake = study
    fake.handlers["study.poster"] = lambda call: plot(call, **fields)
    failed = generate(client, course_id)
    assert failed.status_code == 502 and failed.json()["detail"]["code"] == "poster_failed"
    fake.handlers["study.poster"] = plot
    assert client.post(url(course_id, tail="regenerate")).status_code == 202
    client.portal.call(client.app.state.study.posters.wait)
    assert client.get(url(course_id)).status_code == 200


def test_other_visual_types_are_typed(study):
    client, course_id, fake = study
    fake.handlers["study.poster"] = lambda call: {
        **EMPTY,
        "type": "flow",
        "caption": "Signals pass through a system.",
        "nodes": [{"id": "in", "label": "Input"}, {"id": "out", "label": "Output"}],
        "edges": [{"from_node": "in", "to_node": "out", "label": None}],
        "layout": "line",
    }
    visual = generate(client, course_id).json()["visual"]
    assert visual == {
        "type": "flow",
        "nodes": [{"id": "in", "label": "Input"}, {"id": "out", "label": "Output"}],
        "edges": [{"from": "in", "to": "out", "label": None}],
        "layout": "line",
    }


def test_a_poster_from_an_older_topic_text_regenerates(study):
    client, course_id, _ = study
    assert generate(client, course_id).status_code == 200
    path = client.app.state.study.layout.course_root(course_id) / "study-cache/posters/c-ft.json"
    record = json.loads(path.read_text())
    path.write_text(json.dumps({**record, "key": "older-title"}))
    assert client.get(url(course_id)).status_code == 202


def test_posters_are_closed_under_exam_conditions(study):
    client, course_id, _ = study
    client.post(f"/courses/{course_id}/study/mocks", json={"timed": True, "minutes": 30})
    assert client.get(url(course_id)).status_code == 409
    assert client.get(url(course_id, "missing")).status_code == 409
