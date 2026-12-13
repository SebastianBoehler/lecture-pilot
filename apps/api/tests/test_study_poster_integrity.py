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


def _seal_without_rebuild(client, course_id, path_name):
    """Ingestion writes materials before it commits the next knowledge revision."""
    from lecturepilot.study.ingest.paths import KnowledgePaths
    from lecturepilot.study.ingest.snapshot_store import write_materials
    from lecturepilot.study.knowledge import Material

    from study_api_support import snapshot

    _, materials = snapshot(course_id, sealed=True)
    changed = [
        Material(**{**m.model_dump(), "sealed": True}) if m.path == path_name else m
        for m in materials.materials
    ]
    paths = KnowledgePaths(client.app.state.layout, course_id)
    write_materials(paths, materials.model_copy(update={"materials": changed}))


def test_a_cached_poster_is_withheld_once_its_page_is_sealed(study):
    client, course_id, _ = study
    assert generate(client, course_id).status_code == 200
    _seal_without_rebuild(client, course_id, "lecture.pdf")
    refused = client.get(url(course_id))
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "no_teaching_page"


def test_numbers_expressions_and_short_keys_are_checked_field_by_field():
    from lecturepilot.study.items import McqChoice
    from lecturepilot.study_api.help_content import leaks
    from lecturepilot.study_api.poster_content import poster_leaks

    from study_api_support import _item, private

    number = _item("n", "numeric", private=private("n", ("k1",), numeric_answer=2.5))
    assert poster_leaks(["2.50 units"], [], number)
    assert poster_leaks(["max(x,2.5)"], [], number) and leaks("max(x,2.5)", number)
    assert poster_leaks([], [2.5], number) and not poster_leaks(["1 and 0"], [1.0], number)
    one = _item("o", "numeric", private=private("o", ("k1",), numeric_answer=1.0))
    assert not poster_leaks(["fall off like 1/k", "k = 1"], [1.0], one)  # 0 and 1 reveal nothing
    assert poster_leaks(["The answer to this exercise is 1."], [], one)
    assert poster_leaks(["Ergebnis: 1"], [], one)
    minus = _item("m1", "numeric", private=private("m1", ("k1",), numeric_answer=-1.0))
    assert poster_leaks(["slope -1"], [], minus)  # -1 is not exempt
    choice = _item(
        "m", "mcq",
        choices=[McqChoice(id="A", text="Yes"), McqChoice(id="B", text="No")],
        private=private("m", ("k1",), mcq_key="A"),
    )  # fmt: skip
    assert poster_leaks(["The correct answer is A: Yes."], [], choice)
    algebra = _item("e", private=private("e", ("k1",), answer_expression="x^2"))
    assert poster_leaks(["A caption", "x*x"], [], algebra)
    assert not poster_leaks(["A caption", "exp(-x)"], [], algebra)


def test_an_unreadable_area_file_is_never_overwritten(client):
    from study_api_support import FakeStructured, seed, use_models

    course_id = seed(client, sealed=True)
    use_models(client, FakeStructured({}))
    path = client.app.state.study.layout.course_root(course_id) / "areas.json"
    path.write_text("{not json")
    assert client.get(f"/courses/{course_id}/knowledge/areas").status_code == 503
    assert path.read_text() == "{not json"
    assert client.get(f"/courses/{course_id}/knowledge/concepts").status_code == 200


def test_no_directory_is_created_outside_the_course(study, tmp_path):
    client, course_id, _ = study
    outside = tmp_path / "outside"
    outside.mkdir()
    root = client.app.state.study.layout.course_root(course_id)
    (root / "study-cache").symlink_to(outside, target_is_directory=True)
    with pytest.raises(OSError):
        client.get(url(course_id))
    assert not (outside / "posters").exists()
