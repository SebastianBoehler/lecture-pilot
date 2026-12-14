"""A correct number certifies only a one-criterion rubric, and model verdicts need visible
support (I09): an unlocated `met` is `unclear`, never a pass."""

import pytest

from lecturepilot.study_api.answers import StoredAnswer
from lecturepilot.study_api.grade_settle import deterministic
from lecturepilot.study_api.grader import grade_call

from study_api_support import _item, private


def numeric(criteria):
    return _item("n", "numeric", private=private("n", criteria, numeric_answer=2.5))


def test_a_number_decides_only_a_single_criterion_rubric():
    assert deterministic(numeric(("k1",)), "a", "standard", StoredAnswer(numeric="2.5"))
    method_and_result = numeric(("k1", "k2"))
    assert deterministic(method_and_result, "a", "standard", StoredAnswer(numeric="2.5")) is None
    worked = StoredAnswer(numeric="9", markdown="x = 5/2 by the shift rule")
    assert deterministic(numeric(("k1",)), "a", "standard", worked) is None  # working counts


def verdicts(met, quote=None, region=None):
    outcome = "met" if met else "unmet"
    return [
        {"criterion_id": c, "outcome": outcome, "quote": quote, "region": region}
        for c in ("k1", "k2")
    ]


def outcomes(result):
    return [(v["outcome"], v["basis"]) for v in result["verdicts"]]


def test_unlocated_affirmative_verdicts_are_unclear():
    item = numeric(("k1", "k2")).model_copy(update={"form": "free_response"})
    typed = StoredAnswer(markdown="F(w) is the integral of f(t) e^{-iwt}")
    check = grade_call(item, typed, []).validate
    out = {"named_error": None, "error_severity": None, "correction_hint": None}
    fabricated = check({"verdicts": verdicts(True, "a sentence never written"), **out,
                        "uncertain": False})  # fmt: skip
    assert outcomes(fabricated) == [("unclear", "judgement")] * 2
    assert all(v["quote"] is None for v in fabricated["verdicts"])
    quoted = check({"verdicts": verdicts(True, "integral of f(t)"), **out, "uncertain": False})
    assert outcomes(quoted) == [("met", "quote")] * 2
    photo = grade_call(item, StoredAnswer(), [(b"img", "image/png")]).validate
    nowhere = photo({"verdicts": verdicts(True), **out, "uncertain": False})
    assert outcomes(nowhere) == [("unclear", "judgement")] * 2
    beyond = photo({"verdicts": verdicts(True, region={"image": 3, "box": None}), **out,
                    "uncertain": False})  # fmt: skip
    assert outcomes(beyond) == [("unclear", "judgement")] * 2
    region = {"image": 0, "box": [0.1, 0.2, 0.6, 0.4]}
    located = photo({"verdicts": verdicts(True, region=region), **out, "uncertain": False})
    assert outcomes(located) == [("met", "region")] * 2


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


OUT = {"named_error": None, "error_severity": None, "correction_hint": None, "uncertain": False}


def test_a_blank_quote_never_locates_a_judgement():
    item = numeric(("k1", "k2")).model_copy(update={"form": "free_response"})
    check = grade_call(item, StoredAnswer(markdown="some derivation"), []).validate
    for blank in ("   ", "\n", "..."):
        result = check({"verdicts": verdicts(True, blank), **OUT})
        assert outcomes(result) == [("unclear", "judgement")] * 2


def test_quotes_may_cite_the_chosen_option_the_final_answer_or_the_step_order():
    from lecturepilot.study.items import McqChoice

    choices = [McqChoice(id="a", text="The spectrum is periodic"),
               McqChoice(id="b", text="The spectrum is continuous")]  # fmt: skip
    mcq = _item("m", "mcq", choices=choices, private=private("m", ("k1", "k2"), mcq_key="a"))
    check = grade_call(mcq, StoredAnswer(choice="a"), []).validate
    chosen = check({"verdicts": verdicts(True, "spectrum is periodic"), **OUT})
    assert outcomes(chosen) == [("met", "quote")] * 2
    other = check({"verdicts": verdicts(True, "spectrum is continuous"), **OUT})
    assert outcomes(other) == [("unclear", "judgement")] * 2  # not what was submitted
    final = grade_call(numeric(("k1", "k2")), StoredAnswer(numeric="2.5"), []).validate
    assert outcomes(final({"verdicts": verdicts(True, "2.5"), **OUT})) == [("met", "quote")] * 2
    steps = ["B: integrate", "A: differentiate"]
    ordered = grade_call(numeric(("k1", "k2")), StoredAnswer(), [], ordered=steps)
    assert "B: integrate" in ordered.prompt
    located = ordered.validate({"verdicts": verdicts(True, "integrate"), **OUT})
    assert outcomes(located) == [("met", "quote")] * 2


def test_a_quote_locates_math_whatever_its_delimiters():
    """Models quote display math as inline math (or drop the delimiters): a correct formula
    the learner wrote must still count as located, never become `unclear`."""
    item = numeric(("k1", "k2")).model_copy(update={"form": "free_response"})
    typed = StoredAnswer(markdown="Mittel:\n\\[\\hat\\mu=\\frac1n\\sum_i X_i.\\]\nund $$S^2$$")
    check = grade_call(item, typed, []).validate
    for quote in ("\\(\\hat\\mu=\\frac1n\\sum_i X_i\\)", "\\hat\\mu=\\frac1n\\sum_i X_i", "$S^2$"):
        assert outcomes(check({"verdicts": verdicts(True, quote), **OUT})) == [("met", "quote")] * 2
    elsewhere = check({"verdicts": verdicts(True, "\\(\\hat\\sigma\\)"), **OUT})
    assert outcomes(elsewhere) == [("unclear", "judgement")] * 2
