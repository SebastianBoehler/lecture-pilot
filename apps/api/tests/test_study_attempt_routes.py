"""Attempt lifecycle over HTTP: attempt-first order, self-mark before the grade, corrections."""

import pytest

from study_api_support import FakeStructured, grade_all, seed, use_models, wait_grades


@pytest.fixture
def study(client):
    course_id = seed(client)
    fake = FakeStructured(
        {
            "study.grade": grade_all(met=False),
            "study.correction": lambda call: {"success": True, "feedback_markdown": "Fixed."},
            "study.hint": lambda call: {"prompt": "What is given?", "cue": "Think of symmetry."},
        }
    )
    use_models(client, fake)
    return client, course_id, fake


def url(course_id: str, attempt_id: str = "", tail: str = "") -> str:
    base = f"/courses/{course_id}/study/attempts"
    return "/".join(p for p in (base, attempt_id, tail) if p)


def start(client, course_id, item_id, **body):
    response = client.post(url(course_id), json={"item_id": item_id, **body})
    assert response.status_code in (200, 201), response.text
    return response.json()


def answer(client, course_id, attempt_id, **fields):
    return client.post(
        url(course_id, attempt_id, "answer"), data={"idempotency_key": "k", **fields}
    )


def reveal(client, course_id, attempt_id, confidence=3):
    rated = client.post(url(course_id, attempt_id, "confidence"), json={"confidence": confidence})
    assert rated.status_code == 200, rated.text
    return client.post(url(course_id, attempt_id, "reveal"))


def test_model_graded_attempt_runs_attempt_first(study):
    client, course_id, fake = study
    first = client.post(url(course_id), json={"item_id": "fr-one"})
    assert first.status_code == 201 and "SECRET" not in first.text
    attempt = first.json()
    assert attempt["stage"] == "issued" and attempt["self_mark"] == "pending"
    again = client.post(url(course_id), json={"item_id": "fr-one"})
    assert again.status_code == 200 and again.json()["attempt_id"] == attempt["attempt_id"]
    aid = attempt["attempt_id"]

    assert client.post(url(course_id, aid, "reveal")).status_code == 409
    committed = answer(client, course_id, aid, markdown="F(w) = e^{iwt}")
    assert committed.status_code == 200 and committed.json()["stage"] == "committed"
    assert "SECRET" not in committed.text
    assert (
        client.post(url(course_id, aid, "confidence"), json={"confidence": 3}).json()["stage"]
        == "rated"
    )

    revealed = client.post(url(course_id, aid, "reveal")).json()
    assert revealed["stage"] == "revealed"
    assert revealed["reveal"]["reference_markdown"].startswith("SECRET reference")
    wait_grades(client)
    withheld = client.get(url(course_id, aid, "grade")).json()
    assert withheld["status"] == "done" and withheld["withheld"] and withheld["verdicts"] == []
    assert withheld["named_error"] is None
    late = client.post(url(course_id, aid, "confidence"), json={"confidence": 2})
    assert late.status_code == 409

    marked = client.post(url(course_id, aid, "self-mark"), json={"criteria_met": []}).json()
    assert marked["self_mark"] == "saved" and marked["criteria_met"] == []
    grade = marked["grade"]
    assert grade["named_error"] == "Sign error" and grade["error_severity"] == "major"
    assert grade["grader"] == "model" and not grade["withheld"] and grade["score"] == 0
    assert marked["stage"] == "correcting" and marked["correction_allowed"]
    twice = client.post(url(course_id, aid, "self-mark"), json={"skip": True})
    assert twice.status_code == 409

    result = client.post(url(course_id, aid, "correction"), json={"markdown": "e^{-iwt}"})
    assert result.json() == {"success": True, "feedback_markdown": "Fixed."}
    done = client.get(url(course_id, aid)).json()
    assert done["stage"] == "done" and done["correction"]["success"]
    assert not done["correction_allowed"]
    grade_call = next(c for c in fake.calls if c.stage == "study.grade")
    assert "F(w) = e^{iwt}" in grade_call.prompt and "F(w)" not in grade_call.context


def test_commit_is_idempotent_and_validated(study):
    client, course_id, _ = study
    aid = start(client, course_id, "fr-one")["attempt_id"]
    assert answer(client, course_id, aid).status_code == 422  # empty
    both = answer(client, course_id, aid, markdown="x", could_not_start="true")
    assert both.status_code == 422
    assert answer(client, course_id, aid, markdown="x").status_code == 200
    assert answer(client, course_id, aid, markdown="x").status_code == 200
    other = answer(client, course_id, aid, markdown="y")  # e.g. a stale tab
    assert other.status_code == 409 and other.json()["code"] == "answer_committed_elsewhere"


def test_could_not_start_skips_confidence_and_scores_zero(study):
    client, course_id, fake = study
    aid = start(client, course_id, "fr-two")["attempt_id"]
    view = answer(client, course_id, aid, could_not_start="true").json()
    assert view["stage"] == "rated"
    assert client.post(url(course_id, aid, "confidence"), json={"confidence": 1}).status_code == 409
    view = client.post(url(course_id, aid, "reveal")).json()
    assert view["self_mark"] == "skipped" and view["grade"]["score"] == 0
    assert not [c for c in fake.calls if c.stage == "study.grade"]


def test_mcq_is_graded_at_once_and_corrected_by_choice(study):
    client, course_id, fake = study
    attempt = start(client, course_id, "mcq-one")
    assert [c["id"] for c in attempt["item"]["choices"]] == ["A", "B"]
    aid = attempt["attempt_id"]
    assert answer(client, course_id, aid, markdown="no choice").status_code == 422
    assert answer(client, course_id, aid, choice="B").status_code == 200
    view = reveal(client, course_id, aid).json()
    assert view["reveal"]["correct_choice"] == "A"
    # The answer key settled it: no self-mark step, the result shows with the reveal.
    assert view["self_mark"] == "not_needed" and view["stage"] == "correcting"
    marked = client.post(url(course_id, aid, "self-mark"), json={"criteria_met": []})
    assert marked.status_code == 409
    assert view["grade"]["grader"] == "deterministic" and not view["grade"]["withheld"]
    assert view["grade"]["named_error"] == "Chose distractor B"
    assert view["grade"]["correction_hint"] == "Quadratic terms do not appear."
    missing = client.post(url(course_id, aid, "correction"), json={"markdown": "because"})
    assert missing.status_code == 422
    wrong = client.post(url(course_id, aid, "correction"), json={"markdown": "b", "choice": "B"})
    assert wrong.json()["success"] is False
    right = client.post(url(course_id, aid, "correction"), json={"markdown": "a", "choice": "A"})
    assert right.json()["success"] is True
    assert client.get(url(course_id, aid)).json()["stage"] == "done"
    assert not [c for c in fake.calls if c.stage in ("study.grade", "study.correction")]


def test_numeric_answers_accept_decimal_commas(study):
    client, course_id, _ = study
    aid = start(client, course_id, "num-one")["attempt_id"]
    answer(client, course_id, aid, numeric="2,5")
    view = reveal(client, course_id, aid).json()
    assert view["self_mark"] == "not_needed"
    assert view["grade"]["score"] == 1 and view["grade"]["verified"]
    assert view["stage"] == "done"


def test_ordering_steps_are_opaque_and_graded_by_permutation(study):
    client, course_id, _ = study
    attempt = start(client, course_id, "ord-one")
    item = attempt["item"]
    assert item["subparts"] == [] and len(item["ordering_steps"]) == 3
    steps = item["ordering_steps"]
    assert all(s["id"].startswith("s") and s["id"] not in ("a", "b", "c") for s in steps)
    aid = attempt["attempt_id"]
    assert answer(client, course_id, aid, ordering='["x"]').status_code == 422
    by_text = {s["text"]: s["id"] for s in steps}
    right = [by_text["Step a text"], by_text["Step b text"], by_text["Step c text"]]
    wrong = [right[1], right[0], right[2]]
    import json

    assert answer(client, course_id, aid, ordering=json.dumps(wrong)).status_code == 200
    view = reveal(client, course_id, aid).json()
    assert view["reveal"]["ordering_solution"] == right
    assert view["self_mark"] == "not_needed"
    assert view["grade"]["named_error"] == "Steps out of order"


def test_help_before_commit_is_persisted_and_marks_assistance(study):
    client, course_id, fake = study
    aid = start(client, course_id, "fr-one")["attempt_id"]
    hint = client.post(url(course_id, aid, "help"), json={"level": "prompt"}).json()
    assert hint["content_markdown"] == "What is given?" and hint["before_commit"]
    client.post(url(course_id, aid, "help"), json={"level": "cue"})
    assert len([c for c in fake.calls if c.stage == "study.hint"]) == 1  # cached per revision
    step = client.post(url(course_id, aid, "help"), json={"level": "worked_step"})
    assert step.status_code == 404  # a one-sentence solution has no safe first step
    view = client.get(url(course_id, aid)).json()
    assert view["assisted"] and view["help_used"] == ["prompt", "cue"]
    assert [h["level"] for h in view["help"]] == ["prompt", "cue"]
    answer(client, course_id, aid, markdown="x")
    late = client.post(url(course_id, aid, "help"), json={"level": "cue"})
    assert late.status_code == 409
    unrated = client.post(url(course_id, aid, "help"), json={"level": "sibling_worked_example"})
    assert unrated.status_code == 409 and unrated.json()["code"] == "confidence_required"
    client.post(url(course_id, aid, "confidence"), json={"confidence": 2})
    sibling = {"level": "sibling_worked_example"}
    reserved = client.post(url(course_id, aid, "help"), json=sibling)
    # Two other fresh problems, including an applied check, remain on this topic.
    assert reserved.status_code == 200
    assert reserved.json()["source_item_id"] == "fr-two"
    other = start(client, course_id, "fr-two")["attempt_id"]
    answer(client, course_id, other, markdown="seen now")
    example = client.post(url(course_id, aid, "help"), json=sibling)
    assert example.json()["source_item_id"] == "fr-two" and not example.json()["before_commit"]


def test_hints_that_leak_the_reference_are_rejected(study):
    client, course_id, fake = study
    fake.handlers["study.hint"] = lambda call: {
        "prompt": "SECRET reference solution text for fr-one with enough length",
        "cue": "ok",
    }
    aid = start(client, course_id, "fr-one")["attempt_id"]
    refused = client.post(url(course_id, aid, "help"), json={"level": "prompt"})
    assert refused.status_code == 502
    view = client.get(url(course_id, aid)).json()
    assert view["help"] == [] and not view["assisted"]


def test_lesson_mode_attempts_count_as_assisted(study):
    client, course_id, _ = study
    attempt = start(client, course_id, "num-one", mode="lesson")
    assert attempt["mode"] == "lesson" and attempt["assisted"]


def test_failed_grades_can_be_retried(study):
    client, course_id, fake = study

    def broken(call):
        raise RuntimeError("provider down")

    fake.handlers["study.grade"] = broken
    aid = start(client, course_id, "fr-one")["attempt_id"]
    answer(client, course_id, aid, markdown="x")
    reveal(client, course_id, aid)
    wait_grades(client)
    view = client.post(url(course_id, aid, "self-mark"), json={"criteria_met": ["k1", "k2"]}).json()
    assert view["grade"]["status"] == "failed" and view["stage"] == "graded"
    fake.handlers["study.grade"] = grade_all(met=True)
    client.post(url(course_id, aid, "regrade"))
    wait_grades(client)
    view = client.get(url(course_id, aid)).json()
    assert view["grade"]["status"] == "done" and view["grade"]["verified"]
    assert view["stage"] == "done"


def test_disagreement_is_disputed_until_resolved(study):
    client, course_id, _ = study
    aid = start(client, course_id, "fr-one")["attempt_id"]
    assert client.post(url(course_id, aid, "dispute"), json={}).status_code == 409
    answer(client, course_id, aid, markdown="x")
    reveal(client, course_id, aid)
    wait_grades(client)
    view = client.post(url(course_id, aid, "self-mark"), json={"criteria_met": ["k1", "k2"]})
    grade = view.json()["grade"]
    assert grade["disputed"] and not grade["verified"] and not view.json()["correction_allowed"]
    resolved = client.post(url(course_id, aid, "resolve"), json={"resolution": "upheld"}).json()
    assert resolved["verified"] and not resolved["disputed"]
    assert client.get(url(course_id, aid)).json()["correction_allowed"]
    again = client.post(url(course_id, aid, "resolve"), json={"resolution": "voided"})
    assert again.status_code == 409


def test_learner_can_dispute_an_agreeing_grade(study):
    client, course_id, fake = study
    fake.handlers["study.grade"] = grade_all(met=True)
    aid = start(client, course_id, "fr-two")["attempt_id"]
    answer(client, course_id, aid, markdown="x")
    reveal(client, course_id, aid)
    wait_grades(client)
    client.post(url(course_id, aid, "self-mark"), json={"criteria_met": ["k1", "k2"]})
    grade = client.post(url(course_id, aid, "dispute"), json={"reason": "luck"}).json()
    assert grade["disputed"] and not grade["verified"]
    body = {"resolution": "overturned", "criteria_met": ["k1"]}
    resolved = client.post(url(course_id, aid, "resolve"), json=body).json()
    assert not resolved["verified"] and resolved["outcome"] == "unverified"  # owner only
    assert [v["met"] for v in resolved["verdicts"]] == [True, False]


def test_unknown_attempts_and_items_are_404(study):
    client, course_id, _ = study
    assert client.get(url(course_id, "a" + "0" * 32)).status_code == 404
    assert client.post(url(course_id), json={"item_id": "nope-item"}).status_code == 404
    assert client.get(url(course_id, "../x")).status_code == 404


def test_without_choices_reveal_names_the_right_option(study):
    from lecturepilot.study_api.attempts import issue
    from lecturepilot.study_api.store import StudyStore

    client, course_id, fake = study
    store = StudyStore(client.app.state.layout, "local-owner", "test")
    item = store.item(course_id, "mcq-one")
    aid, _ = issue(store, course_id, item, "review", "without_choices")
    view = client.get(url(course_id, aid)).json()
    assert view["item"]["choices"] == [] and view["variant"] == "without_choices"
    assert answer(client, course_id, aid, markdown="It is linear").status_code == 200
    shown = reveal(client, course_id, aid).json()["reveal"]
    assert shown["correct_choice"] == "A" and shown["correct_choice_text"] == "Linear"
    assert [c["id"] for c in shown["choices"]] == ["A", "B"]
    fake.handlers["study.grade"] = grade_all(met=True)
    wait_grades(client)
    assert [c.stage for c in fake.calls] == ["study.grade"]  # rubric-graded, not by key
