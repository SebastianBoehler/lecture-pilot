"""Generated gap items: deterministic checks, one critic call, at most one repair."""

import pytest

from lecturepilot.study.ingest.artifacts import ArtifactStore
from lecturepilot.study.ingest.calls import StepRunner
from lecturepilot.study.ingest.gap_checks import check_gap_item, needed_forms
from lecturepilot.study.ingest.gaps import fill_gap
from lecturepilot.study.ingest.paths import KnowledgePaths

from ingest_course import critic, gap_item, repair
from ingest_helpers import FakeModel, make_course


def mcq(**changes):
    item = {
        **gap_item("recall_or_explain"),
        "form": "mcq",
        "mcq_key": "A",
        "choices": [{"id": "A", "text": "x"}, {"id": "B", "text": "y"}],
        "option_explanations": ["right", "wrong"],
    }
    return {**item, **changes}


def test_checks_catch_each_contract_violation():
    ids = {"E1"}
    assert check_gap_item(gap_item("applied"), ids) == []
    assert check_gap_item(mcq(), ids) == []
    assert "mcq needs exactly one key among its choices" in check_gap_item(mcq(mcq_key="C"), ids)
    dup = mcq(choices=[{"id": "A", "text": "x"}, {"id": "A", "text": "y"}])
    assert "mcq needs two or more distinct choices" in check_gap_item(dup, ids)
    numeric = {**gap_item("applied"), "form": "numeric", "numeric_answer": "roughly 2"}
    assert check_gap_item(numeric, ids) == ["numeric answer does not parse"]
    assert check_gap_item({**gap_item("applied"), "points": 5.0}, ids) == [
        "criterion points must sum to the item points"
    ]
    assert check_gap_item({**gap_item("applied"), "excerpt_ids": ["E9"]}, ids) == [
        "anchors must cite provided excerpts"
    ]


def test_slots_fill_each_concept_to_four_items_two_applied():
    assert needed_forms(0, 0) == ["recall_or_explain"] * 2 + ["applied"] * 2
    assert needed_forms(1, 0) == ["recall_or_explain", "applied", "applied"]
    assert needed_forms(2, 1) == ["recall_or_explain", "applied"]
    assert needed_forms(3, 0) == ["applied", "applied"]
    assert needed_forms(3, 2) == ["recall_or_explain"]
    assert needed_forms(4, 2) == []


@pytest.fixture
def runner(tmp_path):
    layout, course_id = make_course(tmp_path)

    def build(handlers):
        model = FakeModel(handlers)
        return StepRunner(model, ArtifactStore(KnowledgePaths(layout, course_id)), {}), model

    return build


CONCEPT = {"title": "Fourier transform", "summary": "Maps signals", "kind": "concept"}


async def test_failed_item_is_repaired_once_and_hidden_if_still_broken(runner):
    broken = {**gap_item("applied"), "points": 7.0}

    def gaps(request):
        return {"items": [gap_item("recall_or_explain"), broken]}

    def flag_first(request):
        verdicts = critic(request)["verdicts"]
        verdicts[0] = {"index": 0, "ok": False, "category": "ambiguous", "detail": "two readings"}
        return {"verdicts": verdicts}

    def still_broken(request):
        return {"items": [gap_item("recall_or_explain"), broken]}

    step_runner, model = runner(
        {"gaps": gaps, "gap-critic": flag_first, "gap-repair": still_broken}
    )
    result = await fill_gap(
        step_runner, CONCEPT, {"E1": "excerpt"}, ["recall_or_explain", "applied"]
    )
    assert model.steps() == ["gaps", "gap-critic", "gap-repair"]
    assert [n for n, _ in result["items"]] == [0]
    assert result["hidden"] == [[1, ["criterion points must sum to the item points"]]]
    assert "two readings" in model.requests[-1].prompt  # findings reach the repair call


async def test_passing_items_need_no_repair(runner):
    def gaps(request):
        return {"items": [gap_item("applied")]}

    step_runner, model = runner({"gaps": gaps, "gap-critic": critic, "gap-repair": repair})
    result = await fill_gap(step_runner, CONCEPT, {"E1": "excerpt"}, ["applied"])
    assert model.steps() == ["gaps", "gap-critic"] and len(result["items"]) == 1


def test_top_up_keeps_the_first_generated_item_of_each_needed_kind():
    from lecturepilot.study.ingest.gap_checks import top_up

    visible = [[0, "r0"], [1, "r1"], [3, "a3"]]  # slot 2 (applied) was hidden
    assert top_up(visible, ["recall_or_explain", "applied", "applied"]) == [[0, "r0"], [3, "a3"]]
    assert top_up(visible, ["applied"]) == [[3, "a3"]]
    assert top_up(visible, []) == []
