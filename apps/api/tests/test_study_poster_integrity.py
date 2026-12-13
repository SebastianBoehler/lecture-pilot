"""Poster integrity: teaching pages only, answer leaks, sealed isolation, stale publication."""

import json

import pytest

from lecturepilot.study_api import routes_posters
from lecturepilot.study_api.job_records import read_record

from study_api_support import FakeStructured, digest, seed, use_models
from test_study_poster_routes import EMPTY, generate, plot, url


@pytest.fixture
def study(client):
    course_id = seed(client, sealed=True)
    fake = FakeStructured({"study.poster": plot})
    use_models(client, fake)
    return client, course_id, fake


def record_path(client, course_id, concept_id="c-ft"):
    root = client.app.state.study.layout.course_root(course_id)
    return root / "study-cache" / "posters" / f"{concept_id}.json", root


def test_the_model_sees_teaching_pages_only(study):
    client, course_id, fake = study
    assert generate(client, course_id).status_code == 200
    context = fake.calls[0].context
    assert "lecture.pdf" in context and "sheet.pdf" not in context
    assert "SECRET" not in context and "exam-2025" not in context


@pytest.mark.parametrize(
    "fields",
    [
        {"caption": "The answer is 2.5."},
        {"caption": "Die Antwort ist 2,5."},
        {"caption": "Correct answer A: linear"},
        {"type": "bars", "bars": [{"label": "x", "value": 2.5}, {"label": "y", "value": 1}]},
        {"type": "formula", "tex": "$x$"},
        {
            "type": "flow",
            "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
            "edges": [{"from_node": "a", "to_node": "a", "label": None}],
        },
        {"type": "flow", "nodes": [{"id": "", "label": "A"}, {"id": "<b>", "label": "B"}]},
    ],
)
def test_leaking_or_malformed_posters_fail_cleanly(study, fields):
    client, course_id, fake = study
    fake.handlers["study.poster"] = lambda call: plot(call, **{**EMPTY, **fields})
    failed = generate(client, course_id)
    assert failed.status_code == 502 and failed.json()["detail"]["code"] == "poster_failed"


def test_sealed_answers_do_not_influence_posters(study):
    client, course_id, fake = study
    sealed_line = "SECRET reference solution text for sealed-one with enough length"
    fake.handlers["study.poster"] = lambda call: plot(call, caption=sealed_line[:150])
    assert generate(client, course_id).status_code == 200


def test_a_poster_whose_source_is_no_longer_teaching_regenerates(study):
    client, course_id, _ = study
    assert generate(client, course_id).status_code == 200
    path, _ = record_path(client, course_id)
    record = json.loads(path.read_text())
    path.write_text(json.dumps({**record, "sources": [digest("exam-2025.pdf")]}))
    assert client.get(url(course_id)).status_code == 202


def test_a_superseded_generation_does_not_publish(study):
    client, course_id, _ = study
    store = client.app.state.study
    from lecturepilot.study_api.store import StudyStore

    local = StudyStore(store.layout, "owner", store.session_id)
    first = routes_posters._claim(local, course_id, "c-ft", running=False)
    second = routes_posters._claim(local, course_id, "c-ft", running=False, restart=True)
    ready = {"status": "ready", "key": "k", "sources": [], "generated_at": "x", "caption": "c"}
    routes_posters._publish(local, course_id, "c-ft", first, {**ready, "visual": {}})
    path, root = record_path(client, course_id)
    assert read_record(path, root) == {
        "status": "generating",
        "generation": second,
        "key": read_record(path, root)["key"],
    }


def test_a_failure_while_preparing_is_recorded_once(study, monkeypatch):
    client, course_id, fake = study

    def broken(*args, **kwargs):
        raise OSError("page store unavailable")

    monkeypatch.setattr(routes_posters, "concept_excerpts", broken)
    failed = generate(client, course_id)
    assert failed.status_code == 502 and failed.json()["detail"]["code"] == "poster_failed"
    assert client.get(url(course_id)).status_code == 502 and fake.calls == []


def test_regenerate_is_refused_under_exam_conditions(study):
    client, course_id, _ = study
    client.post(f"/courses/{course_id}/study/mocks", json={"timed": True, "minutes": 30})
    assert client.post(url(course_id, tail="regenerate")).status_code == 409
