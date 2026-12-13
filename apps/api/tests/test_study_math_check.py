"""Safe symbolic equivalence and units: a restricted grammar, bounded construction, no eval."""

import time

import pytest

from lecturepilot.study import math_parse
from lecturepilot.study.math_check import check_expression, check_quantity, parse_unit
from lecturepilot.study.math_parse import MathInputError, parse


@pytest.mark.parametrize(
    ("given", "reference"),
    [
        ("2x+2", "2(x+1)"),
        ("x^2-1", "(x-1)(x+1)"),
        ("\\frac{1}{2}x", "x/2"),
        ("sin(x)^2+cos(x)^2", "1"),
        ("y = 2x + 1", "2x - y + 1 = 0"),
        ("x = 3", "3"),
        ("v_0 t + 1/2 a t^2", "t(v_0 + a t/2)"),
        ("2·π·r", "2 pi r"),
        ("ln(e^x)", "x"),
        ("1,5x", "3x/2"),
    ],
)
def test_equivalent_forms_are_equal(given, reference):
    assert check_expression(given, reference).result == "equal"


@pytest.mark.parametrize(
    ("given", "reference"),
    [("sqrt(x^2)", "x"), ("X+1", "x+1"), ("2x", "x^2"), ("y = 2x", "y = 2x + 1"), ("x", "y = x")],
)
def test_different_answers_are_refuted(given, reference):
    assert check_expression(given, reference).result == "different"


@pytest.mark.parametrize(
    "hostile",
    [
        "__import__('os').system('true')",
        "lambda: 1",
        "x.__class__",
        "eval('1')",
        "open('/etc/passwd')",
        "[x for x in ()]",
        "9^9^9^9",
        "2^64^64",
        "x^(10^10)",
        "1e999999999",
        "9" * 40,
        "(" * 30 + "x" + ")" * 30,
        "exp(" * 14 + "x" + ")" * 14,
        "x" * 300,
        "x+" * 150 + "x",
        "sin x",
    ],
)
def test_hostile_or_oversized_input_is_refused_quickly(hostile):
    started = time.perf_counter()
    assert check_expression(hostile, "x").result in ("invalid", "different")
    assert time.perf_counter() - started < 1.0


def test_learner_text_never_reaches_sympy_parsers(monkeypatch):
    import sympy

    def forbidden(*args, **kwargs):
        raise AssertionError("string parsing of learner text")

    monkeypatch.setattr(sympy, "sympify", forbidden)
    monkeypatch.setattr(sympy, "parse_expr", forbidden, raising=False)
    monkeypatch.setattr("builtins.eval", forbidden)
    assert check_expression("2(x+1)", "2x+2").result == "equal"


def test_caps_are_enforced_by_the_parser():
    with pytest.raises(MathInputError):
        parse("x" * (math_parse.MAX_CHARS + 1))
    with pytest.raises(MathInputError):
        parse("+".join(["x"] * (math_parse.MAX_TOKENS // 2 + 2)))
    with pytest.raises(MathInputError):
        parse("2^(3^(4^(5^(6^(7^(8^(9^(2^(3^(4^(5^(6^7))))))))))))")


def test_quantities_compare_in_the_reference_unit():
    assert check_quantity("45 km/h", 12.5, None, "m/s").result == "equal"
    assert check_quantity("3e8 m s^-1", 3e8, None, "m/s").result == "equal"
    assert check_quantity("20 °C", 293.15, 0.01, "K").result == "equal"
    assert check_quantity("1,5 kJ", 1500, None, "J").result == "equal"
    assert check_quantity("sqrt(2)/2", 0.7071, None, None).result == "equal"
    assert check_quantity("12.5", 12.5, None, "m/s").reason == "missing unit"
    assert check_quantity("12.5 kg", 12.5, None, "m/s").reason == "wrong unit or dimension"
    assert check_quantity("12.5 m/s", 12.5, None, None).result == "inconclusive"
    assert check_quantity("12.6 m/s", 12.5, 0.05, "m/s").result == "different"
    assert check_quantity("x m/s", 12.5, None, "m/s").result == "invalid"


@pytest.mark.parametrize("unit", ["m^99", "kg**10", "import os", "m/(s/(kg))", "nonsenseunit"])
def test_unit_grammar_is_restricted(unit):
    with pytest.raises(MathInputError):
        parse_unit(unit)


@pytest.mark.parametrize(
    ("given", "reference"),
    [
        ("abs(x-4)", "4-x"),  # agree for every x < 4
        ("abs(x-40)", "40-x"),  # agree beyond any sampling range: piecewise is never proven
        ("1e-20 x", "2e-20 x"),  # tiny scale: a fixed absolute floor would hide it
        ("x + 1e-12", "x"),
    ],
)
def test_sampling_never_certifies_what_it_cannot_see(given, reference):
    assert check_expression(given, reference).result in ("different", "inconclusive")


def test_tiny_and_zero_quantities_use_scale_aware_tolerances():
    elementary = 1.602e-19
    assert check_quantity("0 C", elementary, None, "C").result == "different"
    assert check_quantity("1.6e-19 C", elementary, None, "C").result == "equal"
    assert check_quantity("3.2e-19 C", elementary, None, "C").result == "different"
    assert check_quantity("0 m", 0.0, None, "m").result == "equal"
    assert check_quantity("5 m", 0.0, None, "m").result == "different"
    assert check_quantity("1e-30 m", 0.0, None, "m").result == "inconclusive"


def test_an_unreadable_reference_unit_defers_instead_of_dropping_the_unit():
    from lecturepilot.study.ingest.rubric import answer_unit

    assert answer_unit("m·s⁻²") == "m·s⁻²"
    assert check_quantity("9.81 m/s^2", 9.81, None, "m·s⁻²").result == "equal"
    assert check_quantity("9.81", 9.81, None, "m·s⁻²").reason == "missing unit"
    assert answer_unit("Newton-Meter ✓") == "Newton-Meter ✓"  # kept: invalid, not absent
    assert answer_unit("  ") is None
    for given in ("9.81", "9.81 N m"):
        assert check_quantity(given, 9.81, None, "Newton-Meter ✓").result == "inconclusive"
