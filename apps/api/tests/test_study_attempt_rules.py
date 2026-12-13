"""Attempt rules from the C3 review: one attempt per item, confidence gate, withheld results,
effective adjudication, resume of unfinished work and set identity from the log."""

from datetime import date, timedelta

import pytest

from lecturepilot.study.items import ItemPrivate, McqChoice, RubricCriterion
from lecturepilot.study_api.attempts import issue
from lecturepilot.study_api.help_content import names_expression, safe_first_step
from lecturepilot.study_api.store import StudyStore

from study_api_support import FakeStructured, _item, grade_all, seed, use_models, wait_grades
from test_study_attempt_routes import answer, reveal, start, url


@pytest.fixture
def study(client):
    course_id = seed(client, exam_date=(date.today() + timedelta(days=30)).isoformat())
    fake = FakeStructured(
        {
            "study.grade": grade_all(met=False),
            "study.correction": lambda call: {"success": True, "feedback_markdown": "Fixed."},
        }
    )
    use_models(client, fake)
    return client, course_id, fake


def conflict(response, code="attempt_open_elsewhere") -> dict:
    assert response.status_code == 409, response.text
    body = response.json()
    assert body["code"] == code, body
    return body


def test_an_item_open_in_one_mode_is_never_reused_in_another(study):
    client, course_id, _ = study
    first = start(client, course_id, "mcq-one", mode="new")["attempt_id"]
    body = conflict(client.post(url(course_id), json={"item_id": "mcq-one", "mode": "lesson"}))
    assert body["attempt_id"] == first and body["mode"] == "new"
    lesson = start(client, course_id, "num-one", mode="lesson")["attempt_id"]
    body = conflict(client.post(url(course_id), json={"item_id": "num-one", "mode": "new"}))
    assert body["attempt_id"] == lesson and body["mode"] == "lesson"
    again = client.post(url(course_id), json={"item_id": "num-one", "mode": "lesson"})
    assert again.status_code == 200 and again.json()["attempt_id"] == lesson


def test_a_choice_free_review_is_not_reopened_with_choices(study):
    client, course_id, _ = study
    store = StudyStore(client.app.state.layout, "local-owner", "test")
    aid, _ = issue(store, course_id, store.item(course_id, "mcq-one"), "review", "without_choices")
    body = conflict(client.post(url(course_id), json={"item_id": "mcq-one", "mode": "review"}))
    assert body["attempt_id"] == aid


def test_reveal_and_post_commit_help_wait_for_confidence(study):
    client, course_id, _ = study
    aid = start(client, course_id, "fr-one")["attempt_id"]
    answer(client, course_id, aid, markdown="x")
    conflict(client.post(url(course_id, aid, "reveal")), "confidence_required")
    help_ = client.post(url(course_id, aid, "help"), json={"level": "worked_step"})
    conflict(help_, "confidence_required")
    assert reveal(client, course_id, aid).status_code == 200


def _results(client, course_id: str) -> tuple[dict, dict]:
    progress = client.get(f"/courses/{course_id}/study/progress").json()
    diagnostics = client.get(f"/courses/{course_id}/study/diagnostics").json()
    return progress, diagnostics


def test_a_result_is_withheld_everywhere_until_the_self_mark(study):
    client, course_id, fake = study
    grades = {}
    for item_id, met in (("fr-one", False), ("fr-two", True)):
        fake.handlers["study.grade"] = grade_all(met=met)
        aid = start(client, course_id, item_id)["attempt_id"]
        answer(client, course_id, aid, markdown="x")
        reveal(client, course_id, aid)
        wait_grades(client)
        grades[item_id] = (aid, client.get(url(course_id, aid, "grade")).json())
    (failed, fail_grade), (passed, pass_grade) = grades["fr-one"], grades["fr-two"]
    assert fail_grade == pass_grade  # nothing tells a pass from a fail
    assert fail_grade["withheld"] and fail_grade["outcome"] is None and fail_grade["score"] is None
    assert not fail_grade["verified"] and not fail_grade["dispute_allowed"]
    assert client.get(url(course_id, failed)).json()["grade"] == fail_grade
    progress, diagnostics = _results(client, course_id)
    assert progress["error_log"] == [] and "Sign error" not in str(progress)
    assert all(c["counts"]["failures"] == 0 for c in progress["concepts"])
    assert not [p for p in diagnostics["predictions"] if p["attempt_id"] in (failed, passed)]

    client.post(url(course_id, failed, "self-mark"), json={"criteria_met": []})
    progress, _ = _results(client, course_id)
    assert [e["attempt_id"] for e in progress["error_log"]] == [failed]
    released = client.get(url(course_id, failed, "grade")).json()
    assert released["outcome"] == "failed" and released["dispute_allowed"]


def test_could_not_start_offers_no_dispute(study):
    client, course_id, _ = study
    aid = start(client, course_id, "fr-two")["attempt_id"]
    answer(client, course_id, aid, could_not_start="true")
    grade = client.post(url(course_id, aid, "reveal")).json()["grade"]
    assert grade["score"] == 0 and not grade["dispute_allowed"]
    assert client.post(url(course_id, aid, "dispute"), json={}).status_code == 409


def test_an_overturned_grade_shows_the_adjudicated_points(study):
    client, course_id, _ = study
    aid = start(client, course_id, "mcq-one")["attempt_id"]
    answer(client, course_id, aid, choice="B")
    assert reveal(client, course_id, aid).json()["grade"]["dispute_allowed"]  # keyed: no self-mark
    disputed = client.post(url(course_id, aid, "dispute"), json={}).json()
    assert disputed["disputed"] and not disputed["dispute_allowed"]
    body = {"resolution": "overturned", "criteria_met": ["k1"]}
    grade = client.post(url(course_id, aid, "resolve"), json=body).json()
    # the learner's own verdict is shown, but it is never verified evidence
    assert not grade["verified"] and grade["outcome"] == "unverified" and grade["score"] == 1
    assert not grade["dispute_allowed"]
    verdict = {"criterion_id": "k1", "met": True, "quote": None, "outcome": "met"}
    verdict |= {"basis": "owner", "region": None}
    assert grade["verdicts"] == [verdict]
    assert grade["named_error"] is None and grade["grader"] == "owner"
    view = client.get(url(course_id, aid)).json()
    assert view["stage"] == "done" and not view["correction_allowed"]


def _resume(client, course_id: str, attempt_id: str) -> dict | None:
    today = client.get("/study/today", params={"timezone": "UTC"}).json()
    course = next(c for c in today["courses"] if c["course_id"] == course_id)
    return next((e for e in course["entries"] if e.get("attempt_id") == attempt_id), None)


def test_unfinished_steps_resume_from_today_and_block_reissue(study):
    client, course_id, _ = study
    aid = start(client, course_id, "fr-one")["attempt_id"]
    answer(client, course_id, aid, markdown="x")
    steps = []
    for action in ("confidence", "reveal", "self-mark", "correction", None):
        entry = _resume(client, course_id, aid)
        steps.append(entry and entry["stage"])
        if entry is None:
            break
        assert entry["kind"] == "resume"
        conflict(client.post(url(course_id), json={"item_id": "fr-one"}))
        if action == "confidence":
            client.post(url(course_id, aid, action), json={"confidence": 2})
        elif action == "reveal":
            client.post(url(course_id, aid, action))
            wait_grades(client)
        elif action == "self-mark":
            client.post(url(course_id, aid, action), json={"criteria_met": []})
        else:
            client.post(url(course_id, aid, action), json={"markdown": "fixed"})
    assert steps == ["rate_confidence", "reveal", "self_mark", "correct", None]


def test_a_lost_side_file_does_not_release_a_mock_attempt(study):
    client, course_id, _ = study
    mock = client.post(f"/courses/{course_id}/study/mocks", json={"timed": True}).json()
    aid = next(iter(mock["attempts"].values()))
    store = StudyStore(client.app.state.layout, "local-owner", "test")
    store.paths(course_id).attempt_meta(aid).unlink()
    for tail, body in (("confidence", {"confidence": 2}), ("reveal", None)):
        refused = client.post(url(course_id, aid, tail), json=body)
        assert refused.status_code == 409 and refused.json().get("mock_id") == mock["mock_id"]
    refused = answer(client, course_id, aid, markdown="x")
    assert refused.status_code == 409 and "SECRET" not in refused.text


def test_a_pre_commit_step_never_gives_the_answer_away():
    def item(form="free_response", solution="", **extra):
        criteria = [RubricCriterion(id="k1", text="right", points=1.0)]
        private = ItemPrivate(
            reference=solution, criteria=criteria, criteria_source="reference", **extra
        )
        return _item("q", form, private=private)

    steps = "Write down the definition.\n\nSubstitute the values.\n\nSo the result is 2.5."
    assert safe_first_step(item(solution="One sentence with the whole answer 2.5.")) is None
    choices = [McqChoice(id="A", text="x"), McqChoice(id="B", text="y")]
    keyed = item(solution=steps).private.model_copy(update={"mcq_key": "A"})
    mcq = _item("m", "mcq", choices=choices, private=keyed)
    assert safe_first_step(mcq) is None
    assert safe_first_step(item(solution=steps)) == "Write down the definition."
    leaky = "Start from 2.5 and stop.\n\nThen check.\n\nDone, it is 2.5."
    assert safe_first_step(item("numeric", leaky, numeric_answer=2.5)) is None


def test_a_first_step_never_reveals_a_symbolic_final_answer():
    def derivation(solution: str):
        private = ItemPrivate(
            worked_solution=solution,
            criteria=[RubricCriterion(id="k1", text="result", points=1, check="result")],
            criteria_source="reference",
            answer_expression="2*x",
        )
        return _item("d", "derivation", private=private)

    for leak in ("By the power rule the derivative is 2x.", "We get $f'(x) = 2 x$ here.",
                 "Differentiate: d/dx x^2 = x + x, done for now."):  # fmt: skip
        solution = f"{leak}\n\nCheck it at a point.\n\nSo f'(x) = 2x."
        assert names_expression(leak, "2*x") and safe_first_step(derivation(solution)) is None
    fine = (
        "Recall the power rule for x^n.\n\nApply it to the square, term by term.\n\nSo f'(x) = 2x."
    )
    assert safe_first_step(derivation(fine)) == "Recall the power rule for x^n."
