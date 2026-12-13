"""Lessons are bound to the sources and revisions they were written from (I08)."""

import pytest

from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.snapshot_store import write_snapshot

from study_api_support import FakeStructured, seed, snapshot, use_models
from test_study_lesson_routes import generate, lesson_output, url


@pytest.fixture
def study(client):
    course_id = seed(client)
    fake = FakeStructured({"study.lesson": lesson_output})
    use_models(client, fake)
    return client, course_id, fake


def rewrite(client, course_id, *, revision="k1", seal_lecture=False):
    knowledge, materials = snapshot(course_id)
    if seal_lecture:
        sealed = [
            m.model_copy(update={"sealed": True}) if m.path == "lecture.pdf" else m
            for m in materials.materials
        ]
        materials = materials.model_copy(update={"materials": sealed})
        knowledge = knowledge.model_copy(update={"materials": sealed})
    knowledge = knowledge.model_copy(update={"revision": revision})
    write_snapshot(KnowledgePaths(client.app.state.layout, course_id), knowledge, materials, {}, {})


@pytest.mark.parametrize("change", ["sealed source", "new revision"])
def test_a_lesson_whose_inputs_changed_is_regenerated(study, change):
    client, course_id, _ = study
    assert generate(client, course_id).status_code == 200
    if change == "sealed source":
        rewrite(client, course_id, seal_lecture=True)
    else:
        rewrite(client, course_id, revision="k2")
    stale = client.get(url(course_id))
    if change == "sealed source":  # its only open page is gone: nothing may be served
        assert stale.status_code == 409 and "markdown" not in stale.text
    else:
        assert stale.status_code == 202 and stale.json() == {"status": "generating"}


def test_a_generation_overtaken_by_a_change_is_not_saved(study):
    client, course_id, fake = study

    def changing(call):
        rewrite(client, course_id, revision="k2")  # the course changes while the model runs
        return lesson_output(call)

    fake.handlers["study.lesson"] = changing
    first = client.get(url(course_id))
    assert first.status_code == 202
    client.portal.call(client.app.state.study.lessons.wait)
    fake.handlers["study.lesson"] = lesson_output
    again = client.get(url(course_id))
    assert again.status_code == 202  # nothing stale was published; generation restarts
    client.portal.call(client.app.state.study.lessons.wait)
    assert client.get(url(course_id)).status_code == 200
