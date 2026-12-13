"""Ordering items are keyed by the solution's order, never by the printed order (B09)."""

import pytest

from lecturepilot.study.ingest.assemble_items import authentic_item
from lecturepilot.study.ingest.join import Draft
from lecturepilot.study_api.answers import StoredAnswer
from lecturepilot.study_api.grade_settle import deterministic
from lecturepilot.study_api.grader import grade_call
from lecturepilot.study_api.item_wire import canonical_steps, has_steps, printed_steps
from lecturepilot.study_api.paper_sheet import LABELS, SheetEntry, _solution_lines

from study_api_support import FakeStructured, seed, use_models

CRITERIA = {"criteria": [{"text": "Order", "points": 1.0}]}


def draft(labels, order):
    task = {
        "stem": "Put the steps in order.",
        "subparts": [{"label": x, "stem": f"Step {x}", "points": None} for x in labels],
        "choices": [],
        "form": "ordering",
        "points": None,
        "start_page": 1,
        "end_page": 1,
        "est_minutes": 3,
        "difficulty_hint": None,
    }
    built = Draft(
        id="it-o", path="s.pdf", digest="0" * 64, origin="exercise_sheet", label="1", task=task
    )
    built.reference, built.step_order = "A then B then C", order
    built.family_id = "fam-o"
    return authentic_item(built, CRITERIA, ["c"], "active")


def test_shuffled_print_keeps_the_solution_order():
    item = draft(["C", "A", "B"], ["A", "B", "C"])
    assert item.form == "ordering" and has_steps(item)
    labels = {sid: label for _, sid, label, _ in printed_steps(item, "a1")}
    assert [labels[sid] for sid in canonical_steps(item, "a1")] == ["A", "B", "C"]


@pytest.mark.parametrize(
    ("labels", "order"),
    [(["C", "A", "B"], None), (["A", "A", "B"], ["A", "A", "B"]), (["A", "B"], ["A", "C"])],
)
def test_ordering_without_a_unique_stated_permutation_is_answered_in_writing(labels, order):
    item = draft(labels, order)
    assert item.form == "free_response" and not has_steps(item)
    assert item.private.step_order is None


def test_solution_sheet_and_paper_grading_use_the_printed_numbers():
    item = draft(["C", "A", "B"], ["A", "B", "C"])
    printed = printed_steps(item, "a1")
    number = {label: n for n, _, label, _ in printed}
    lines = _solution_lines(SheetEntry(1, item, "a1", "standard"), LABELS["en"])
    expected = ", ".join(str(number[x]) for x in ["A", "B", "C"])
    assert ("label", f"Order: {expected}") in lines
    call = grade_call(item, StoredAnswer(), [], printed)
    assert "Correct order of the steps: A, B, C" in call.context
    assert f"({number['A']}) = step A" in call.prompt
    assert "printed on this learner's sheet" not in call.context


def test_answering_in_printed_order_is_wrong_and_solution_order_is_right():
    item = draft(["C", "A", "B"], ["A", "B", "C"])
    printed = [sid for _, sid, _, _ in printed_steps(item, "a1")]
    by_label = {label: sid for _, sid, label, _ in printed_steps(item, "a1")}
    as_printed = [by_label[x] for x in ["C", "A", "B"]]
    for order, met in ((as_printed, False), (canonical_steps(item, "a1"), True)):
        fields = deterministic(item, "a1", "standard", StoredAnswer(ordering=order))
        assert [v["met"] for v in fields["criteria_verdicts"]] == [met]
    assert sorted(printed) == sorted(as_printed)


def test_the_route_grades_the_solution_order(client):
    course_id = seed(client)
    use_models(client, FakeStructured())
    base = f"/courses/{course_id}/study/attempts"
    attempt = client.post(base, json={"item_id": "ord-one"}).json()
    steps = {s["text"].split()[1]: s["id"] for s in attempt["item"]["ordering_steps"]}
    url = f"{base}/{attempt['attempt_id']}"
    order = "[" + ",".join(f'"{steps[x]}"' for x in ["a", "b", "c"]) + "]"
    response = client.post(f"{url}/answer", data={"idempotency_key": "k", "ordering": order})
    assert response.status_code == 200, response.text
    client.post(f"{url}/confidence", json={"confidence": 2})
    client.post(f"{url}/reveal")
    client.post(f"{url}/self-mark", json={"skip": True})
    assert client.get(url).json()["grade"]["outcome"] == "passed"


def test_solution_sheet_names_a_missing_reference_and_long_questions_may_break():
    from lecturepilot.study_api.paper_sheet import Sheet, html_source, tex_source

    bare = draft(["A", "B"], None)
    bare = bare.model_copy(update={"private": bare.private.model_copy(update={"reference": ""})})
    long = draft(["C", "A", "B"], ["A", "B", "C"])
    sheet = Sheet("Mock", "en", None, [SheetEntry(1, bare, "a1", "standard"),
                                       SheetEntry(2, long, "a2", "standard")], [])  # fmt: skip
    tex = tex_source(sheet, solutions=True, markup=False)
    assert "No reference solution is available" in tex and "minipage" not in tex
    assert "Step A" in tex_source(sheet, solutions=False, markup=False)  # subparts printed
    assert "break-inside:avoid" not in html_source(sheet, solutions=True)
