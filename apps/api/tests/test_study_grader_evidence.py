"""A correct number certifies only a one-criterion rubric, and model verdicts need visible
support (I09)."""

import pytest

from lecturepilot.study_api.answers import StoredAnswer
from lecturepilot.study_api.grader import deterministic, grade_call

from study_api_support import _item, private


def numeric(criteria):
    return _item("n", "numeric", private=private("n", criteria, numeric_answer=2.5))


def test_a_number_decides_only_a_single_criterion_rubric():
    assert deterministic(numeric(("k1",)), "a", "standard", StoredAnswer(numeric="2.5"))
    method_and_result = numeric(("k1", "k2"))
    assert deterministic(method_and_result, "a", "standard", StoredAnswer(numeric="2.5")) is None
    worked = StoredAnswer(numeric="9", markdown="x = 5/2 by the shift rule")
    assert deterministic(numeric(("k1",)), "a", "standard", worked) is None  # working counts


def verdicts(met, quote=None):
    return [{"criterion_id": c, "met": met, "quote": quote} for c in ("k1", "k2")]


def test_unsupported_affirmative_verdicts_are_uncertain():
    item = numeric(("k1", "k2")).model_copy(update={"form": "free_response"})
    typed = StoredAnswer(markdown="F(w) is the integral of f(t) e^{-iwt}")
    check = grade_call(item, typed, []).validate
    out = {"named_error": None, "error_severity": None, "correction_hint": None}
    fabricated = check({"verdicts": verdicts(True, "a sentence never written"), **out,
                        "uncertain": False})  # fmt: skip
    assert fabricated["uncertain"] and all(v["quote"] is None for v in fabricated["verdicts"])
    quoted = check({"verdicts": verdicts(True, "integral of f(t)"), **out, "uncertain": False})
    assert not quoted["uncertain"]
    handwritten = grade_call(item, StoredAnswer(), [(b"img", "image/png")]).validate
    assert not handwritten({"verdicts": verdicts(True), **out, "uncertain": False})["uncertain"]


@pytest.mark.parametrize("missing", ["error_severity", "correction_hint", "named_error"])
def test_a_miss_needs_its_error_severity_and_hint(missing):
    item = numeric(("k1", "k2")).model_copy(update={"form": "free_response"})
    check = grade_call(item, StoredAnswer(markdown="wrong"), []).validate
    output = {
        "verdicts": verdicts(False),
        "named_error": "Sign error",
        "error_severity": "major",
        "correction_hint": "Check the sign.",
        "uncertain": False,
    }
    with pytest.raises(ValueError):
        check(output | {missing: None})
