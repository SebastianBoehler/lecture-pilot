"""Lesson explainers: typed specs, names per role, finite at the start, trees only."""

import math

import pytest

from lecturepilot.study_api.explainer import ExplainerOut, explainer_payload, explainer_text
from lecturepilot.study_api.plot_expression import parse_plot_expression
from lecturepilot.study_api.plot_math import evaluate


def layer(kind, expression, **fields):
    return {"kind": kind, "label": kind, "expression": expression,
            **{k: fields.get(k) for k in ("lower", "upper", "count", "batch")}}  # fmt: skip


def spec(*layers, parameters=None, readouts=(), **over):
    return ExplainerOut.model_validate(
        {
            "x_label": "x",
            "y_label": "y",
            "x_min": 0.0,
            "x_max": 10.0,
            "y_min": None,
            "y_max": None,
            "parameters": parameters
            if parameters is not None
            else [{"name": "lam", "label": "λ", "min": 0.5, "max": 3, "step": 0.5, "value": 1}],
            "layers": list(layers),
            "readouts": [{"label": r, "expression": e} for r, e in readouts],
            **over,
        }
    )


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("t_inv(0.975, 4)", 2.7764451052),  # scipy.stats.t.ppf
        ("t_cdf(2, 10)", 0.9633059826),
        ("norm_inv(0.975)", 1.9599639845),
        ("norm_cdf(1)", 0.8413447461),
        ("choose(10, 3)", 120.0),
        ("fact(5)", 120.0),
        ("step(0 - 0.1) + sign(0 - 3)", -1.0),
    ],
)
def test_statistics_functions_match_reference_values(text, value):
    tree = parse_plot_expression(text, require=())
    assert evaluate(tree, {}) == pytest.approx(value, abs=1e-6)


def test_failures_evaluate_to_nan_not_exceptions():
    for text in ("log(0 - 1)", "1/0", "gamma(0)", "(0 - 8)^0.5", "t_inv(2, 3)"):
        assert math.isnan(evaluate(parse_plot_expression(text, require=()), {}))


def test_a_distribution_explainer_becomes_trees():
    payload = explainer_payload(
        spec(
            layer("curve", "lam*exp(-lam*x)"),
            layer("area", "lam*exp(-lam*x)", lower="1", upper="1 + 1/lam"),
            layer("samples", "-log(1-u)/lam", count="2000"),
            layer("marker", "1/lam"),
            readouts=[("E[X]", "1/lam")],
        )
    )
    area = payload["layers"][1]
    assert area["lower_tree"] == 1.0 and area["upper_tree"] == ["+", 1.0, ["/", 1.0, "lam"]]
    assert "expression" not in str(payload) and "lam*exp" not in str(payload)


@pytest.mark.parametrize(
    ("layers", "reason"),
    [
        ([layer("curve", "lam*exp(-lam*y)")], "unknown name"),
        ([layer("curve", "__import__('os')")], "unexpected"),
        ([layer("marker", "x")], "besides markers"),
        ([layer("curve", "u*x")], "unknown name 'u'"),
        ([layer("samples", "lam")], "must use u or z"),
        ([layer("area", "x", lower="x")], "unknown name 'x'"),
        ([layer("curve", "1/(x - 100)"), layer("marker", "log(0 - lam)")], "not finite"),
        ([layer("curve", "log(0 - x - 1)")], "draws nothing"),
        ([layer("series", "prev + z"), layer("curve", "x")], "drawn alone"),
        ([layer("intervals", "z", count="10")], "confidence level"),
        ([], "1 to 6 layers"),
    ],
)
def test_rejects_specs_outside_the_grammar(layers, reason):
    with pytest.raises(ValueError, match=reason):
        explainer_payload(spec(*layers))


@pytest.mark.parametrize(
    "parameter",
    [
        {"name": "x", "label": "x", "min": 0, "max": 1, "step": 0.1, "value": 0.5},
        {"name": "t_cdf", "label": "t", "min": 0, "max": 1, "step": 0.1, "value": 0.5},
        {"name": "n", "label": "n", "min": 0, "max": 1, "step": 0.1, "value": 2},
        {"name": "n", "label": "n", "min": 0, "max": 1e6, "step": 1, "value": 2},
    ],
)
def test_rejects_unsafe_or_inconsistent_parameters(parameter):
    with pytest.raises(ValueError):
        explainer_payload(spec(layer("curve", "x"), parameters=[parameter]))


def test_indexed_layers_accept_simulation_variables():
    n = {"name": "n", "label": "n", "min": 2, "max": 50, "step": 1, "value": 10}
    payload = explainer_payload(
        spec(
            layer("intervals", "5 + 2*z", lower="5", upper="0.95", count="n"),
            layer("level", "5"),
            parameters=[n],
            x_min=1.0,
            x_max=100.0,
        )
    )
    assert payload["layers"][0]["count_tree"] == "n"
    series = layer("series", "0.9*prev + z", lower="0", batch="n")
    assert explainer_payload(spec(series, parameters=[n], x_max=500.0))["layers"][0]["batch_tree"]


def test_visible_text_carries_readout_values_for_leak_checks():
    payload = explainer_payload(spec(layer("curve", "x"), readouts=[("Mittelwert", "2.5*lam")]))
    assert "2.5" in " ".join(explainer_text(payload))
