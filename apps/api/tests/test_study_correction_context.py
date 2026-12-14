"""The correction check sees the learner's original work and missed criteria (I10)."""

import pytest

from study_api_support import FakeStructured, grade_all, seed, use_models, wait_grades


@pytest.fixture
def study(client):
    course_id = seed(client)
    fake = FakeStructured(
        {
            "study.grade": grade_all(met=False),
            "study.correction": lambda call: {"success": True, "feedback_markdown": "Fixed."},
        }
    )
    use_models(client, fake)
    return client, course_id, fake


def finished(client, course_id, item_id, **answer):
    attempt = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": item_id})
    url = f"/courses/{course_id}/study/attempts/{attempt.json()['attempt_id']}"
    response = client.post(f"{url}/answer", data={"idempotency_key": "k", **answer})
    assert response.status_code == 200, response.text
    client.post(f"{url}/confidence", json={"confidence": 3})
    client.post(f"{url}/reveal")
    wait_grades(client)
    client.post(f"{url}/self-mark", json={"criteria_met": []})
    return url


def correction_call(fake):
    return next(c for c in fake.calls if c.stage == "study.correction")


def test_a_numeric_correction_sees_the_given_number_and_missed_criteria(study):
    client, course_id, fake = study
    url = finished(client, course_id, "num-one", numeric="7.5")
    response = client.post(f"{url}/correction", json={"markdown": "Divide by 3 first."})
    assert response.status_code == 200, response.text
    call = correction_call(fake)
    assert "Numeric answer: 7.5" in call.prompt
    assert "Missed criteria:" in call.prompt and "SECRET criterion k1" in call.prompt
    assert "7.5" not in call.context  # the learner's work follows the cache boundary


def test_typed_work_is_judged_as_a_revision_of_that_work(study):
    client, course_id, fake = study
    url = finished(client, course_id, "fr-one", markdown="F(w) = 2 pi")
    client.post(f"{url}/correction", json={"markdown": "F(w) = 1"})
    call = correction_call(fake)
    assert "Typed answer:\nF(w) = 2 pi" in call.prompt
    assert "first faulty step of this work" in call.prompt


def test_paper_work_never_uploaded_limits_the_check_to_the_revision(study, monkeypatch):
    from lecturepilot.study_api import paper_render

    monkeypatch.setattr(
        paper_render, "compile_pdf", lambda *, source, output: output.write_bytes(b"%PDF")
    )
    client, course_id, fake = study
    sheet = client.post("/study/today/worksheet", json={"course_id": course_id}).json()
    wid = sheet["worksheet_id"]
    client.post(f"/study/worksheets/{wid}/finish", json={})
    item = next(i for i in sheet["items"] if i["form"] == "free_response")
    client.post(f"/study/worksheets/{wid}/items/{item['id']}/self-grade", json={"criteria_met": []})
    attempt_id = sheet["attempts"][item["id"]]
    url = f"/courses/{course_id}/study/attempts/{attempt_id}/correction"
    assert client.post(url, json={"markdown": "Use the shift rule."}).status_code == 200
    call = correction_call(fake)
    assert "no photo was uploaded" in call.prompt
    assert "not available: judge only the revised step" in call.prompt and not call.images


def test_a_correction_that_cannot_be_checked_is_recorded_and_the_day_goes_on(study):
    from lecturepilot.llm.model_client import ModelExecutionError

    client, course_id, fake = study

    def no_credits(call):
        raise ModelExecutionError("OpenAI API credits are exhausted.")

    fake.handlers["study.correction"] = no_credits
    url = finished(client, course_id, "num-one", numeric="7.5")
    response = client.post(f"{url}/correction", json={"markdown": "Divide by 3 first."})
    assert response.status_code == 200, response.text
    assert response.json()["success"] is None
    assert "could not be checked" in response.json()["feedback_markdown"]
    view = client.get(url).json()
    assert view["correction"]["success"] is None and view["correction_allowed"] is False
    assert view["stage"] == "done"


def test_the_check_knows_an_unclear_or_unshown_criterion_is_not_a_wrong_one(monkeypatch):
    from types import SimpleNamespace

    from lecturepilot.study_api import corrections

    monkeypatch.setattr(corrections, "describe_answer", lambda *_: "(answer)")
    criteria = [SimpleNamespace(id=c, text=f"Criterion {c}") for c in "abc"]
    item = SimpleNamespace(private=SimpleNamespace(criteria=criteria))
    verdicts = [
        SimpleNamespace(criterion_id=c, met=False, outcome=o)
        for c, o in zip("abc", ("unmet", "unclear", "not_elicited"), strict=True)
    ]
    grade = SimpleNamespace(verdicts=verdicts, withheld=True)
    text = corrections._original(item, "a1", SimpleNamespace(answer=None, grade=grade))
    assert "- Criterion a\n" in text
    assert "- Criterion b (unclear in the answer, not necessarily wrong)" in text
    assert "- Criterion c (not shown in the answer)" in text


def test_a_failed_correction_says_whether_worked_help_exists(study):
    client, course_id, fake = study
    fake.handlers["study.correction"] = lambda call: {"success": False, "feedback_markdown": "No."}
    url = finished(client, course_id, "fr-one", markdown="F(w) = 2 pi")
    assert client.get(url).json()["worked_help_available"] is False  # no correction yet
    client.post(f"{url}/correction", json={"markdown": "F(w) = 1"})
    view = client.get(url).json()
    assert view["correction"]["success"] is False
    assert view["worked_help_available"] is False  # fr-two is its family's last fresh item
    refused = client.post(f"{url}/help", json={"level": "worked_step"})
    assert refused.status_code == 404
    other = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": "fr-two"})
    other_url = f"/courses/{course_id}/study/attempts/{other.json()['attempt_id']}"
    client.post(f"{other_url}/answer", data={"idempotency_key": "k", "markdown": "seen"})
    assert client.get(url).json()["worked_help_available"] is True
    assert client.post(f"{url}/help", json={"level": "worked_step"}).status_code == 200


def test_a_sketch_is_corrected_as_a_verbal_construction(study):
    from lecturepilot.study_api import grader

    client, course_id, fake = study
    url = finished(client, course_id, "fr-one", markdown="F(w) = 2 pi")
    client.post(f"{url}/correction", json={"markdown": "Two overlapping circles A and B."})
    instructions = correction_call(fake).instructions
    assert "typed text" in instructions and "in words" in instructions
    assert "never describe a drawing" in instructions
    assert "describe in words" in grader.INSTRUCTIONS  # the hint asks for what the box accepts
