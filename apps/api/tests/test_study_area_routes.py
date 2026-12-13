"""Subject areas on demand: one validated call, owner renames and moves, exam gating."""

import re

import pytest

from study_api_support import FakeStructured, seed, use_models


def refs(call) -> dict[str, str]:
    return dict(re.findall(r"- (C\d+): ([^—]+?) —", call.context))


def two_areas(call):
    found = refs(call)
    by_title = {title: ref for ref, title in found.items()}
    return {
        "areas": [
            {"title": "Transforms", "topics": [by_title["Fourier transform"]]},
            {"title": "Systems", "topics": [by_title["Convolution"]]},
        ]
    }


@pytest.fixture
def study(client):
    course_id = seed(client, sealed=True)
    fake = FakeStructured({"study.areas": two_areas})
    use_models(client, fake)
    return client, course_id, fake


def url(course_id, tail=""):
    return f"/courses/{course_id}/knowledge/areas" + (f"/{tail}" if tail else "")


def generate(client, course_id):
    first = client.get(url(course_id))
    assert first.status_code == 202 and first.json() == {"status": "generating"}, first.text
    client.portal.call(client.app.state.study.areas.wait)
    return client.get(url(course_id))


def test_areas_are_generated_once_and_assigned_to_concepts(study):
    client, course_id, fake = study
    ready = generate(client, course_id)
    assert ready.status_code == 200, ready.text
    areas = ready.json()["areas"]
    assert [(a["title"], a["concept_count"], a["order"]) for a in areas] == [
        ("Transforms", 1, 0),
        ("Systems", 1, 1),
    ]
    assert areas[0]["exam_weight"] > areas[1]["exam_weight"]
    assert abs(sum(a["exam_weight"] for a in areas) - 1) < 1e-6
    concepts = client.get(f"/courses/{course_id}/knowledge/concepts").json()["concepts"]
    assert {c["id"]: c["area_id"] for c in concepts} == {
        "c-ft": areas[0]["id"],
        "c-conv": areas[1]["id"],
    }
    context = fake.calls[0].context
    assert "SECRET" not in context and "exam-2025" not in context
    assert client.get(url(course_id)).status_code == 200 and len(fake.calls) == 1


def leaves_one_out(assign):
    def handler(call):
        found = refs(call)
        if call.context.splitlines()[1] == "Areas:":
            return {"assignments": [{"topic": r, "area": assign} for r in found]}
        return {"areas": [{"title": "Transforms", "topics": [next(iter(found)), "C99"]}]}

    return handler


def test_topics_the_grouping_leaves_out_get_one_follow_up_call(study):
    client, course_id, fake = study
    fake.handlers["study.areas"] = leaves_one_out("Transforms")
    ready = generate(client, course_id)
    assert ready.status_code == 200, ready.text
    assert [(a["title"], a["concept_count"]) for a in ready.json()["areas"]] == [("Transforms", 2)]
    assert len(fake.calls) == 2 and "C99" not in fake.calls[1].context


def test_a_failed_follow_up_fails_until_regenerated(study):
    client, course_id, fake = study
    fake.handlers["study.areas"] = leaves_one_out("No such area")
    failed = generate(client, course_id)
    assert failed.status_code == 502 and failed.json()["detail"]["code"] == "areas_failed"
    concepts = client.get(f"/courses/{course_id}/knowledge/concepts").json()["concepts"]
    assert {c["area_id"] for c in concepts} == {None}
    fake.handlers["study.areas"] = two_areas
    assert client.post(url(course_id, "regenerate")).status_code == 202
    client.portal.call(client.app.state.study.areas.wait)
    assert client.get(url(course_id)).status_code == 200


def test_owner_renames_and_moves_survive_regeneration(study):
    client, course_id, _ = study
    areas = generate(client, course_id).json()["areas"]
    transforms, systems = areas[0]["id"], areas[1]["id"]
    renamed = client.patch(url(course_id, transforms), json={"title": "Fourier"})
    assert renamed.status_code == 200 and renamed.json()["title"] == "Fourier"
    moved = client.patch(
        f"/courses/{course_id}/knowledge/concepts/c-conv", json={"area_id": transforms}
    )
    assert moved.status_code == 200 and moved.json()["area_id"] == transforms
    assert [a["id"] for a in client.get(url(course_id)).json()["areas"]] == [transforms]
    client.post(url(course_id, "regenerate"))
    client.portal.call(client.app.state.study.areas.wait)
    again = client.get(url(course_id)).json()["areas"]
    assert [(a["id"], a["title"], a["concept_count"]) for a in again] == [
        (transforms, "Fourier", 2)
    ]
    unknown = client.patch(
        f"/courses/{course_id}/knowledge/concepts/c-conv", json={"area_id": "a-x"}
    )
    assert unknown.status_code == 404
    assert client.patch(url(course_id, systems), json={"title": " "}).status_code == 422


def test_areas_are_closed_under_exam_conditions(study):
    client, course_id, _ = study
    mock = client.post(f"/courses/{course_id}/study/mocks", json={"timed": True, "minutes": 30})
    refused = client.get(url(course_id))
    assert refused.status_code == 409 and refused.json()["mock_id"] == mock.json()["mock_id"]


def test_every_area_change_is_refused_under_exam_conditions(study):
    client, course_id, _ = study
    areas = generate(client, course_id).json()["areas"]
    client.post(f"/courses/{course_id}/study/mocks", json={"timed": True, "minutes": 30})
    concept = f"/courses/{course_id}/knowledge/concepts/c-conv"
    assert client.patch(url(course_id, areas[0]["id"]), json={"title": "X"}).status_code == 409
    assert client.patch(concept, json={"area_id": areas[0]["id"]}).status_code == 409
    assert client.post(url(course_id, "regenerate")).status_code == 409


def test_an_emptied_area_can_be_renamed_and_filled_again(study):
    client, course_id, _ = study
    areas = generate(client, course_id).json()["areas"]
    transforms, systems = areas[0]["id"], areas[1]["id"]
    concept = f"/courses/{course_id}/knowledge/concepts/c-conv"
    client.patch(concept, json={"area_id": transforms})
    renamed = client.patch(url(course_id, systems), json={"title": "Filters"})
    assert renamed.status_code == 200
    assert (renamed.json()["title"], renamed.json()["concept_count"]) == ("Filters", 0)
    client.patch(concept, json={"area_id": systems})
    titles = {a["id"]: a["title"] for a in client.get(url(course_id)).json()["areas"]}
    assert titles[systems] == "Filters"


def test_a_superseded_area_generation_does_not_publish(study):
    client, course_id, _ = study
    from lecturepilot.study_api import routes_areas
    from lecturepilot.study_api.area_store import read_areas
    from lecturepilot.study_api.store import StudyStore

    store = StudyStore(client.app.state.study.layout, "owner", "s")
    first = routes_areas._claim(store, course_id, running=False)
    second = routes_areas._claim(store, course_id, running=False, restart=True)
    fake = client.app.state.study.models
    client.portal.call(routes_areas._generate, fake, store, course_id, first)
    record = read_areas(store, course_id)
    assert record["status"] == "generating" and record["generation"] == second


def test_the_failure_fingerprint_follows_titles_and_summaries():
    from lecturepilot.study.knowledge import Concept
    from lecturepilot.study_api.area_store import inputs_key

    def concept(title):
        return Concept(id="c-a", title=title, summary="S", kind="concept", exam_weight=1.0,
                       weight_basis="exercise_frequency")  # fmt: skip

    assert inputs_key([concept("A")], "de") != inputs_key([concept("B")], "de")
