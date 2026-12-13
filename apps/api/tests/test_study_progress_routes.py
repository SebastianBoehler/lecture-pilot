"""Progress counts self-graded passes apart; diagnostics stay experimental; worked examples."""

import pytest

from study_api_support import FakeStructured, grade_all, seed, use_models


@pytest.fixture
def study(client):
    course_id = seed(client)
    use_models(client, FakeStructured())
    return client, course_id


def self_graded_pass(client, course_id, item_id):
    """A full self-mark that no grade verifies (the fake has no grader, so grading fails)."""
    aid = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": item_id})
    base = f"/courses/{course_id}/study/attempts/{aid.json()['attempt_id']}"
    client.post(f"{base}/answer", data={"idempotency_key": "k", "markdown": "F(w) = 1"})
    client.post(f"{base}/confidence", json={"confidence": 4})
    client.post(f"{base}/reveal")
    marked = client.post(f"{base}/self-mark", json={"criteria_met": ["k1", "k2"]})
    assert marked.status_code == 200, marked.text
    return marked.json()


def test_progress_separates_self_graded_passes(study):
    client, course_id = study
    empty = client.get(f"/courses/{course_id}/study/progress")
    assert empty.status_code == 200, empty.text
    zero = {"passes": 0, "verified_passes": 0, "unverified_passes": 0, "by_concept": {}}
    assert empty.json()["self_graded"] == zero
    assert empty.json()["coverage"]["touched_weight"] == 0

    self_graded_pass(client, course_id, "fr-one")
    body = client.get(f"/courses/{course_id}/study/progress").json()
    assert body["self_graded"] == {
        "passes": 1,
        "verified_passes": 0,
        "unverified_passes": 1,
        "by_concept": {"c-ft": 1},
    }
    assert body["coverage"]["by_weight"] == 0  # a self-mark alone earns no mastery credit
    assert body["coverage"]["touched_weight"] == pytest.approx(2 / 3)
    concepts = {c["id"]: c for c in body["concepts"]}
    assert set(concepts) == {"c-ft", "c-conv"}
    assert "SECRET" not in client.get(f"/courses/{course_id}/study/progress").text


def test_verified_passes_count_only_self_marked_full_credit(study):
    client, course_id = study
    use_models(client, FakeStructured({"study.grade": grade_all(met=True)}))
    self_graded_pass(client, course_id, "fr-one")
    client.portal.call(client.app.state.study.grades.wait)
    mcq = client.post(f"/courses/{course_id}/study/attempts", json={"item_id": "mcq-one"})
    base = f"/courses/{course_id}/study/attempts/{mcq.json()['attempt_id']}"
    client.post(f"{base}/answer", data={"idempotency_key": "k", "choice": "A"})
    client.post(f"{base}/confidence", json={"confidence": 4})
    client.post(f"{base}/reveal")
    client.post(f"{base}/self-mark", json={"skip": True})  # full credit, but not self-marked
    counts = client.get(f"/courses/{course_id}/study/progress").json()["self_graded"]
    assert counts["passes"] == counts["verified_passes"] + counts["unverified_passes"] == 1
    assert counts["verified_passes"] == 1


def test_diagnostics_are_flagged_experimental(study):
    client, course_id = study
    self_graded_pass(client, course_id, "fr-one")
    body = client.get(f"/courses/{course_id}/study/diagnostics").json()
    assert body["experimental"] is True
    assert set(body) >= {"log_loss", "predictions", "fsrs_retrievability", "elo_theta"}


def test_worked_example_needs_a_plan_slot_and_marks_the_item_studied(study):
    client, course_id = study
    url = f"/courses/{course_id}/study/worked-examples"
    assert client.get(f"{url}/fr-two").status_code == 409
    self_graded_pass(client, course_id, "fr-one")
    seen = client.get(f"{url}/fr-one")
    assert seen.status_code == 200, seen.text
    body = seen.json()
    assert body["worked_solution_markdown"].startswith("SECRET worked solution for fr-one")
    assert [c["id"] for c in body["criteria"]] == ["k1", "k2"]
    assert client.get(f"{url}/missing").status_code == 404
