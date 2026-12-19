"""Lessons on demand: 202 while generating, validated components, no leaks, exam gating."""

import json
import re

import pytest

from lecturepilot.study_api.paths import StudyPaths

from study_api_support import FakeStructured, digest, seed, use_models


def lesson_output(call, *, prose="The transform maps a signal to its spectrum.", **component):
    item_ids = re.findall(r"item_id=(\S+) form=", call.context)
    check = {
        "after_section": 0,
        "type": "formula_answer",
        "title": "Your turn",
        "prompt": None,
        "item_id": item_ids[0] if item_ids else None,
        "reveal": None,
        "explainer": None,
        "steps": [],
    }
    predict = {**check, "type": "predict_reveal", "item_id": None, "title": "Predict"}
    predict.update(prompt="What happens to a shifted signal?", reveal="Only the phase changes.")
    return {
        "sections": [
            {"heading": "Idea", "markdown": prose},
            {"heading": "Practice", "markdown": "Now apply it."},
        ],
        "components": [{**check, **component}, predict],
        "sources": [{"material_digest": digest("lecture.pdf"), "page": 1}],
    }


@pytest.fixture
def study(client):
    course_id = seed(client, sealed=True)
    fake = FakeStructured({"study.lesson": lesson_output})
    use_models(client, fake)
    return client, course_id, fake


def url(course_id, concept_id="c-ft", tail=""):
    return f"/courses/{course_id}/lessons/{concept_id}" + (f"/{tail}" if tail else "")


def generate(client, course_id, concept_id="c-ft"):
    first = client.get(url(course_id, concept_id))
    assert first.status_code == 202 and first.json() == {"status": "generating"}, first.text
    client.portal.call(client.app.state.study.lessons.wait)
    return client.get(url(course_id, concept_id))


def fences(markdown: str) -> list[dict]:
    return [json.loads(b) for b in re.findall(r":::component\n(.*?)\n:::", markdown, re.S)]


def test_lesson_is_generated_on_read_with_lesson_checks(study):
    client, course_id, fake = study
    ready = generate(client, course_id)
    assert ready.status_code == 200, ready.text
    body = ready.json()
    assert body["concept_id"] == "c-ft" and body["markdown"].startswith("# Fourier transform")
    assert body["sources"] == [
        {"material_digest": digest("lecture.pdf"), "page": 1, "page_end": None,
         "path": "lecture.pdf"}
    ]  # fmt: skip
    blocks = fences(body["markdown"])
    assert [b["type"] for b in blocks] == ["formula_answer", "predict_reveal"]
    assert blocks[0]["data"] == {"item_id": body["item_ids"][0]} and blocks[0]["version"] == 1
    context = fake.calls[0].context
    assert "SECRET" not in context and "exam-2025" not in context
    assert "sheet-solution.pdf" not in context
    # One of the two unseen siblings stays fresh for its delayed check.
    assert len(re.findall(r"item_id=fr-", context)) == 1
    assert "item_id=mcq-one" not in context and "item_id=num-one" not in context

    concepts = client.get(f"/courses/{course_id}/knowledge/concepts").json()["concepts"]
    assert next(c for c in concepts if c["id"] == "c-ft")["has_lesson"] is True

    again = client.post(url(course_id, tail="regenerate"))
    assert again.status_code == 202
    rebuilt = client.get(url(course_id))
    # 202 while the rebuild runs; the instant fake model may already be done under load.
    assert rebuilt.status_code in (200, 202), rebuilt.text
    client.portal.call(client.app.state.study.lessons.wait)
    rebuilt = client.get(url(course_id)).json()
    assert [b["id"] for b in fences(rebuilt["markdown"])] == [b["id"] for b in blocks]

    attempt = client.post(
        f"/courses/{course_id}/study/attempts",
        json={"item_id": body["item_ids"][0], "mode": "lesson"},
    )
    assert attempt.status_code == 201, attempt.text
    assert attempt.json()["assisted"] is True


def test_a_leaking_or_invalid_lesson_fails_until_regenerated(study):
    client, course_id, fake = study
    leak = "SECRET reference solution text for fr-one with enough length"
    fake.handlers["study.lesson"] = lambda call: lesson_output(call, prose=leak)
    failed = generate(client, course_id)
    assert failed.status_code == 502 and "SECRET" not in failed.text
    again = client.get(url(course_id))
    assert again.status_code == 502 and again.json()["detail"]["code"] == "lesson_failed"
    assert again.json()["detail"]["error"]

    # A malformed component (an MCQ check on a written item) is left out, not the lesson.
    fake.handlers["study.lesson"] = lambda call: lesson_output(call, type="mcq_check")
    assert client.post(url(course_id, tail="regenerate")).status_code == 202
    client.portal.call(client.app.state.study.lessons.wait)
    kept = client.get(url(course_id))
    assert kept.status_code == 200 and kept.json()["item_ids"] == []
    assert [f["type"] for f in fences(kept.json()["markdown"])] == ["predict_reveal"]

    fake.handlers["study.lesson"] = lambda call: lesson_output(
        call, prose="See [here](https://example.com)."
    )
    client.post(url(course_id, tail="regenerate"))
    client.portal.call(client.app.state.study.lessons.wait)
    assert client.get(url(course_id)).status_code == 502

    fake.handlers["study.lesson"] = lesson_output
    client.post(url(course_id, tail="regenerate"))
    client.portal.call(client.app.state.study.lessons.wait)
    assert client.get(url(course_id)).status_code == 200


def test_a_withdrawn_check_regenerates_the_lesson(study):
    client, course_id, _ = study
    assert generate(client, course_id).status_code == 200
    meta_path = StudyPaths(client.app.state.layout, "local-owner", course_id).lesson_meta("c-ft")
    meta = json.loads(meta_path.read_text())
    meta_path.write_text(json.dumps({**meta, "item_ids": ["withdrawn-item"]}))
    rebuilt = client.get(url(course_id))
    assert rebuilt.status_code == 202, rebuilt.text


def test_lessons_are_closed_under_exam_conditions(study):
    client, course_id, _ = study
    mock = client.post(f"/courses/{course_id}/study/mocks", json={"timed": True, "minutes": 30})
    refused = client.get(url(course_id))
    assert refused.status_code == 409 and refused.json()["mock_id"] == mock.json()["mock_id"]
    assert client.post(url(course_id, tail="regenerate")).status_code == 409
    assert client.get(url(course_id, "missing")).status_code == 409


def _explainer(curve: str) -> dict:
    return {
        "x_label": "x",
        "y_label": "f(x)",
        "x_min": 0.0,
        "x_max": 5.0,
        "y_min": None,
        "y_max": None,
        "parameters": [
            {"name": "lam", "label": "λ (rate)", "min": 0.5, "max": 3.0, "step": 0.5, "value": 1.0}
        ],
        "layers": [
            {
                "kind": "curve",
                "label": "density",
                "expression": curve,
                "lower": None,
                "upper": None,
                "count": None,
                "batch": None,
            },
        ],  # fmt: skip
        "readouts": [{"label": "E[X]", "expression": "1/lam"}],
    }


def test_explainer_sends_parsed_trees_and_never_expression_text(study):
    client, course_id, fake = study
    component = {"type": "explainer", "item_id": None, "title": "Rate", "prompt": "Raise λ."}
    component["reveal"] = "The density gets steeper."
    fake.handlers["study.lesson"] = lambda call: lesson_output(
        call, **component, explainer=_explainer("lam*exp(-lam*x)")
    )
    ready = generate(client, course_id)
    assert ready.status_code == 200, ready.text
    block = fences(ready.json()["markdown"])[0]
    assert block["type"] == "explainer" and block["data"]["insight"] == component["reveal"]
    spec = block["data"]["explainer"]
    assert spec["layers"][0]["tree"] == ["*", "lam", ["exp", ["*", ["neg", "lam"], "x"]]]
    assert spec["readouts"] == [{"label": "E[X]", "tree": ["/", 1.0, "lam"]}]
    assert "lam*exp" not in ready.text

    fake.handlers["study.lesson"] = lambda call: lesson_output(
        call, **component, explainer=_explainer("__import__('os')")
    )
    client.post(url(course_id, tail="regenerate"))
    client.portal.call(client.app.state.study.lessons.wait)
    unsafe = client.get(url(course_id))  # an unparsable explainer is left out, never sent
    assert unsafe.status_code == 200 and "__import__" not in unsafe.text
    assert all(f["type"] != "explainer" for f in fences(unsafe.json()["markdown"]))


def test_a_malformed_explainer_is_sent_back_once_before_it_is_left_out(study):
    client, course_id, fake = study
    component = {"type": "explainer", "item_id": None, "title": "Rate", "prompt": "Raise λ."}
    spec = _explainer("lam*exp(-lam*x)")
    spec["parameters"][0]["name"] = "u"  # reserved for random draws
    fake.handlers["study.lesson"] = lambda call: lesson_output(
        call, **component, reveal="Steeper.", explainer=spec
    )
    ready = generate(client, course_id)
    assert ready.status_code == 200, ready.text
    assert all(f["type"] != "explainer" for f in fences(ready.json()["markdown"]))
    assert len(fake.rejections) == 1 and "reserved" in fake.rejections[0]


def test_a_lesson_in_an_older_format_regenerates(study):
    client, course_id, _ = study
    assert generate(client, course_id).status_code == 200
    meta_path = StudyPaths(client.app.state.layout, "local-owner", course_id).lesson_meta("c-ft")
    meta = json.loads(meta_path.read_text())
    meta_path.write_text(json.dumps({k: v for k, v in meta.items() if k != "format"}))
    assert client.get(url(course_id)).status_code == 202


def test_a_component_after_the_last_section_counted_from_one_stays_at_the_end(study):
    client, course_id, fake = study
    # Two sections: index 2 is the common one-based reading of "after the last section".
    fake.handlers["study.lesson"] = lambda call: lesson_output(call, after_section=2)
    ready = generate(client, course_id)
    assert ready.status_code == 200, ready.text
    markdown = ready.json()["markdown"]
    assert markdown.index("## Practice") < markdown.index('"formula_answer"')

    fake.handlers["study.lesson"] = lambda call: lesson_output(call, after_section=3)
    client.post(url(course_id, tail="regenerate"))
    client.portal.call(client.app.state.study.lessons.wait)
    placed = client.get(url(course_id))  # nowhere to place it: the component is left out
    assert placed.status_code == 200 and placed.json()["item_ids"] == []


def test_a_mistyped_source_digest_resolves_and_an_unknown_one_is_left_out(study):
    client, course_id, fake = study
    real = digest("lecture.pdf")

    def output(call):
        result = lesson_output(call)
        result["sources"] = [
            {"material_digest": real[:20] + "0" * (len(real) - 20), "page": 1},
            {"material_digest": "f" * 64, "page": 1},
        ]
        return result

    fake.handlers["study.lesson"] = output
    ready = generate(client, course_id)
    assert ready.status_code == 200, ready.text
    assert [s["material_digest"] for s in ready.json()["sources"]] == [real]
    fake.handlers["study.lesson"] = lambda call: {**lesson_output(call), "sources": []}
    client.post(url(course_id, tail="regenerate"))
    client.portal.call(client.app.state.study.lessons.wait)
    assert client.get(url(course_id)).status_code == 502  # a lesson still needs a source


def test_a_dropped_component_still_guards_its_items_answer(study):
    client, course_id, fake = study
    fake.handlers["study.lesson"] = lambda call: lesson_output(
        call, prose="Here the result is 2.5 exactly.", type="mcq_check", item_id="num-one"
    )
    failed = generate(client, course_id)
    assert failed.status_code == 502 and failed.json()["detail"]["code"] == "lesson_failed"


def test_grade_identifies_steps_already_shown_in_a_faded_example(study):
    from study_api_support import grade_all, wait_grades

    client, course_id, fake = study
    fake.handlers["study.grade"] = grade_all(met=True)
    fake.handlers["study.lesson"] = lambda call: lesson_output(
        call, type="faded_worked_example", steps=[{"title": "First", "text": "Collect like terms"}]
    )
    lesson = generate(client, course_id).json()
    item_id = lesson["item_ids"][0]
    url = f"/courses/{course_id}/study/attempts"
    issued = client.post(url, json={"item_id": item_id, "mode": "lesson", "lesson_id": "c-ft"})
    assert issued.status_code == 201
    aid = issued.json()["attempt_id"]
    path = f"{url}/{aid}"
    client.post(f"{path}/answer", data={"markdown": "Only the last step", "idempotency_key": "one"})
    client.post(f"{path}/confidence", json={"confidence": 3})
    client.post(f"{path}/reveal")
    wait_grades(client)
    call = next(c for c in fake.calls if c.stage == "study.grade")
    assert "Collect like terms" in call.prompt
    assert "not_elicited" in call.instructions
