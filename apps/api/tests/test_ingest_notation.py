"""Generated criteria keep math inside delimiters; older saved criteria are redone."""

import pytest

from lecturepilot.study.ingest.artifacts import ArtifactStore
from lecturepilot.study.ingest.calls import OfflineModel, StepRunner
from lecturepilot.study.ingest.criteria import CriteriaOut, check_criteria as _check
from lecturepilot.study.ingest.model_client import ModelRequest
from lecturepilot.study.ingest.notation import bare_latex
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.sealed_extraction import SealedRunner

from ingest_helpers import FakeModel, make_course

K1, K2 = "a" * 64, "b" * 64


def test_bare_latex_finds_commands_and_braced_scripts_outside_delimiters():
    assert bare_latex(r"Gibt \(p_{ij}(t)\) und $\frac{a}{b}$ an.") is None
    assert bare_latex(r"Nennt \[\sum_{i=1}^{n} x_i\] korrekt.") is None
    assert bare_latex("x_1 < x_2 und 5$ Preis") is None
    assert bare_latex("lim_{x→−∞} F(x) = 0") == "_{"
    assert bare_latex(r"P(A\mid B) = 1") == r"\mid"
    assert bare_latex(r"Nennt die Datei C:\Users\Anna.") is None  # a path is no LaTeX
    assert bare_latex(r"Identifies \n as a newline.") is None


def _criteria(text: str) -> CriteriaOut:
    one = {"text": text, "points": 1.0, "check": "reasoning", "facet": "recall"}
    return CriteriaOut.model_validate({"criteria": [{**one, "required": True}]})


def test_criteria_check_rejects_undelimited_math():
    _check(None)(_criteria(r"Nennt \(\lim_{x\to-\infty} F(x) = 0\)."))
    with pytest.raises(ValueError, match="inside"):
        _check(None)(_criteria(r"Nennt lim_{x\to-\infty} F(x) = 0."))
    _check(None, notation=False)(_criteria(r"Nennt lim_{x\to-\infty} F(x) = 0."))  # kept stale


def _request(validate) -> ModelRequest:
    return ModelRequest(
        step="criteria", instructions="", context="", prompt="p", schema={}, validate=validate
    )


def _any(output: dict) -> dict:
    return output


def _validate(output: dict) -> dict:
    if bare_latex(output["text"]):
        raise ValueError("bare")
    return output


async def test_recheck_redoes_a_saved_artifact_that_fails_current_checks(tmp_path):
    layout, course_id = make_course(tmp_path)
    store = ArtifactStore(KnowledgePaths(layout, course_id))
    store.put("criteria", K1, {"output": {"text": "p_{ij}"}})
    store.put("criteria", K2, {"output": {"text": r"\(p_{ij}\)"}})
    model = FakeModel({"criteria": lambda r: {"text": r"\(p_{ij}\)"}})
    runner = StepRunner(model, store, {})
    assert (await runner.call(_request(_validate), K2, tolerate=_any))["output"]["text"]
    assert not model.requests  # a valid saved artifact is reused
    assert (await runner.call(_request(_validate), K1))["output"]["text"] == "p_{ij}"
    redone = await runner.call(_request(_validate), K1, tolerate=_any)
    assert redone["output"]["text"] == r"\(p_{ij}\)" and len(model.requests) == 1
    assert store.get("criteria", K1)["output"]["text"] == r"\(p_{ij}\)"


async def test_recheck_keeps_the_saved_artifact_when_no_model_can_redo_it(tmp_path):
    layout, course_id = make_course(tmp_path)
    store = ArtifactStore(KnowledgePaths(layout, course_id))
    store.put("criteria", K1, {"output": {"text": "p_{ij}"}})
    offline = StepRunner(OfflineModel(), store, {})
    kept = await offline.call(_request(_validate), K1, tolerate=_any)
    assert kept["output"]["text"] == "p_{ij}"
    assert not offline.step("criteria").errors  # offline cannot redo: no failure


async def test_a_sealed_recheck_finds_criteria_saved_while_the_paper_was_open(tmp_path):
    layout, course_id = make_course(tmp_path)
    store = ArtifactStore(KnowledgePaths(layout, course_id))
    store.put("criteria", K1, {"output": {"text": "p_{ij}"}})
    offline = SealedRunner(OfflineModel(), store, {})
    kept = await offline.call(_request(_validate), K1, tolerate=_any)
    assert kept["output"]["text"] == "p_{ij}"
    model = FakeModel({"sealed-criteria": lambda r: {"text": r"\(p_{ij}\)"}})
    redone = await SealedRunner(model, store, {}).call(_request(_validate), K1, tolerate=_any)
    assert redone["output"]["text"] == r"\(p_{ij}\)"
    assert store.get("sealed-criteria", K1)["output"]["text"] == r"\(p_{ij}\)"


async def test_a_failed_redo_keeps_the_saved_result_and_says_so(tmp_path):
    layout, course_id = make_course(tmp_path)
    store = ArtifactStore(KnowledgePaths(layout, course_id))
    store.put("criteria", K1, {"output": {"text": "p_{ij}"}})
    runner = StepRunner(FakeModel({"criteria": lambda r: {"text": "q_{ij}"}}), store, {})
    kept = await runner.call(_request(_validate), K1, tolerate=_any)
    assert kept["output"]["text"] == "p_{ij}"
    assert runner.step("criteria").errors == [
        "criteria: redo failed (ValueError); kept the saved result"
    ]


async def test_a_failed_redo_never_keeps_criteria_that_fail_substantive_checks(tmp_path):
    from lecturepilot.study.ingest.calls import MissingArtifact

    layout, course_id = make_course(tmp_path)
    store = ArtifactStore(KnowledgePaths(layout, course_id))
    store.put("criteria", K1, {"output": {"text": "p_{ij}", "points": 1}})

    def five_points(output: dict) -> dict:
        if output["points"] != 5:
            raise ValueError("criterion points sum to 1, expected 5")
        return output

    offline = StepRunner(OfflineModel(), store, {})
    with pytest.raises(MissingArtifact):
        await offline.call(_request(_validate), K1, tolerate=five_points)
