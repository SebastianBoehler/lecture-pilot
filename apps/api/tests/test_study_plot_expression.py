"""The plot grammar: allowlisted names and functions, bounded size, a tree with no text."""

import pytest

from lecturepilot.study_api.plot_expression import (
    PlotExpressionError,
    parameters_used,
    parse_plot_expression,
)


@pytest.mark.parametrize(
    ("text", "tree"),
    [
        ("max(0, x)", ["max", 0.0, "x"]),
        ("-x^2", ["neg", ["^", "x", 2.0]]),
        ("2^-x", ["^", 2.0, ["neg", "x"]]),
        ("(-1)^x", ["^", ["neg", 1.0], "x"]),
        ("a / (1 + exp(-b*x))", ["/", "a", ["+", 1.0, ["exp", ["*", ["neg", "b"], "x"]]]]),
        ("ln(x) - 1", ["-", ["log", "x"], 1.0]),
        ("x - 1 - 2", ["-", ["-", "x", 1.0], 2.0]),
        ("sin(pi*x)", ["sin", ["*", "pi", "x"]]),
    ],
)
def test_parses_to_a_tree(text, tree):
    assert parse_plot_expression(text) == tree


@pytest.mark.parametrize(
    "text",
    [
        "",
        "2x",  # no implicit multiplication
        "y + 1",
        "max(x)",
        "sin(x, 1)",
        "__import__('os')",
        "x.real",
        "x ** 2",
        "3",  # must depend on x
        "(" * 11 + "x" + ")" * 11,
        "+".join(["x"] * 60),
        "x" * 200,
        "sin x",
        "x +",
        "-1^x",  # ambiguous: (-1)^x or -(1^x)
    ],
)
def test_rejects_anything_outside_the_grammar(text):
    with pytest.raises(PlotExpressionError):
        parse_plot_expression(text)


def test_reports_only_parameters_it_uses():
    assert parameters_used(parse_plot_expression("c + a*x")) == ["a", "c"]
