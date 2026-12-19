"""Interactive lesson explainers: a typed, data-only visual the learner plays with.

The model writes a declarative spec: sliders (`parameters`), up to six layers drawn on one
pair of axes, and live readouts. Every expression is parsed with the plot grammar into a
tree, with the names its role allows; the browser evaluates trees and never text. The
server evaluates each layer at the starting values (random layers with a fixed seed) and
rejects a spec that draws nothing. An explainer is exploration only: it records no evidence.

Names by role: parameters everywhere; `x` in curve, stems and area (and series, as the step
index); `u` ~ U(0,1) and `z` ~ N(0,1) in samples, series and intervals; `prev` (the previous
value) in series. Bounds, counts, markers, levels and readouts use parameters only.
"""

from __future__ import annotations

import math
import random
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

from lecturepilot.study_api.plot_expression import (
    FUNCTIONS,
    PlotExpressionError,
    parse_plot_expression,
)
from lecturepilot.study_api.plot_math import evaluate

LayerKind = Literal["curve", "stems", "area", "samples", "series", "intervals", "marker", "level"]
INDEXED = {"series", "intervals"}  # their x axis is a step or repetition index
FIXED = {"marker", "level"}
MAX_PARAMETERS, MAX_LAYERS, MAX_READOUTS = 4, 6, 4
MAX_POINTS = {"stems": 400, "series": 2000, "intervals": 100}
MAX_DRAWS = 5000
_NAME = re.compile(r"[a-z][a-z0-9]{0,7}")
RESERVED = {"x", "u", "z", "prev", "pi", "e", *FUNCTIONS}
VARIABLES = {
    "curve": ({"x"}, ("x",)),
    "stems": ({"x"}, ("x",)),
    "area": ({"x"}, ("x",)),
    "samples": ({"u", "z"}, ("u", "z")),
    "series": ({"x", "u", "z", "prev"}, ()),
    "intervals": ({"u", "z"}, ("u", "z")),
    "marker": (set(), ()),
    "level": (set(), ()),
    "readout": (set(), ()),
}


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ParameterOut(_Out):
    name: str
    label: str
    min: float
    max: float
    step: float
    value: float


class LayerOut(_Out):
    kind: LayerKind
    label: str
    expression: str
    lower: str | None  # area/stems: highlighted from; series: start value; intervals: true value
    upper: str | None  # area/stems: highlighted to; intervals: confidence level
    count: str | None  # samples: draws; intervals: sample size per interval
    batch: str | None  # series: batch size, draws the batch means


class ReadoutOut(_Out):
    label: str
    expression: str


class ExplainerOut(_Out):
    x_label: str
    y_label: str
    x_min: float
    x_max: float
    y_min: float | None
    y_max: float | None
    parameters: list[ParameterOut]
    layers: list[LayerOut]
    readouts: list[ReadoutOut]


def _text(value: str, field: str, limit: int = 80) -> str:
    text = " ".join(value.split())
    if not text or len(text) > limit or "<" in text:
        raise ValueError(f"explainer {field} needs 1 to {limit} characters without HTML")
    return text


def _parameters(spec: ExplainerOut) -> tuple[list[dict], dict[str, float]]:
    if len(spec.parameters) > MAX_PARAMETERS:
        raise ValueError(f"explainer takes at most {MAX_PARAMETERS} parameters")
    out, start = [], {}
    for p in spec.parameters:
        if p.name in RESERVED:
            raise ValueError(
                f"explainer parameter name {p.name!r} is reserved (x, u, z, prev and function "
                "names); use another, e.g. p for a probability"
            )
        if not _NAME.fullmatch(p.name) or p.name in start:
            raise ValueError(f"explainer parameter name {p.name!r} is not allowed or repeated")
        numbers = (p.min, p.max, p.step, p.value)
        if not all(math.isfinite(v) for v in numbers) or not p.min <= p.value <= p.max:
            raise ValueError(f"explainer parameter {p.name} needs min <= value <= max")
        if not p.min < p.max or not 0 < p.step <= p.max - p.min or (p.max - p.min) / p.step > 2000:
            raise ValueError(f"explainer parameter {p.name} needs a step of at most the range")
        start[p.name] = p.value
        out.append({**p.model_dump(), "label": _text(p.label, "parameter label", 40)})
    return out, start


class _Checker:
    def __init__(self, spec: ExplainerOut, start: dict[str, float]) -> None:
        self.spec, self.start, self.rng = spec, start, random.Random(7)

    def tree(self, text: str | None, kind: str, field: str):
        allowed, require = VARIABLES[kind] if field == "expression" else (set(), ())
        try:
            return parse_plot_expression(
                text or "", frozenset({*self.start, *allowed, "pi", "e"}), require
            )
        except PlotExpressionError as error:
            raise ValueError(f"explainer {kind} {field}: {error}") from error

    def fixed(self, text: str | None, kind: str, field: str):
        tree = self.tree(text, kind, field)
        if not math.isfinite(evaluate(tree, self.start)):
            raise ValueError(f"explainer {kind} {field} is not finite at the starting values")
        return tree

    def draws(self, tree, kind: str, **extra: float) -> None:
        finite = 0
        for _ in range(50):
            env = {**self.start, "u": self.rng.random(), "z": self.rng.gauss(0, 1), **extra}
            finite += math.isfinite(evaluate(tree, env))
        if finite < 25:
            raise ValueError(f"explainer {kind} draws are mostly not finite")

    def layer(self, layer: LayerOut) -> dict:
        kind, spec = layer.kind, self.spec
        out: dict = {"kind": kind, "label": _text(layer.label, "layer label", 60)}
        if kind in FIXED:
            out["tree"] = self.fixed(layer.expression, kind, "expression")
            return out
        tree = out["tree"] = self.tree(layer.expression, kind, "expression")
        if kind in MAX_POINTS:
            points = math.floor(spec.x_max) - math.ceil(spec.x_min) + 1
            if not 1 <= points <= MAX_POINTS[kind]:
                raise ValueError(f"explainer {kind} needs 1 to {MAX_POINTS[kind]} integer x values")
        bounds = {"lower": layer.lower, "upper": layer.upper, "count": layer.count}
        bounds["batch"] = layer.batch
        wanted = {
            "area": ("lower", "upper"), "stems": ("lower", "upper"), "series": ("lower", "batch"),
            "samples": ("count",), "intervals": ("lower", "upper", "count"),
        }.get(kind, ())  # fmt: skip
        for field in wanted:
            if bounds[field] is not None:
                out[f"{field}_tree"] = self.fixed(bounds[field], kind, field)
        if kind == "intervals" and not {"upper_tree", "count_tree"} <= out.keys():
            raise ValueError("explainer intervals need a confidence level (upper) and count")
        if kind in {"curve", "area", "stems"}:
            xs = [spec.x_min + (spec.x_max - spec.x_min) * i / 100 for i in range(101)]
            if kind == "stems":
                xs = list(range(math.ceil(spec.x_min), math.floor(spec.x_max) + 1))
            finite = sum(math.isfinite(evaluate(tree, {**self.start, "x": x})) for x in xs)
            if finite < min(2, len(xs)):
                raise ValueError(f"explainer {kind} draws nothing at the starting values")
        elif kind == "series":
            self.draws(tree, kind, x=1.0, prev=0.0)
        else:
            self.draws(tree, kind)
        return out


def explainer_payload(spec: ExplainerOut | None) -> dict:
    """The validated, tree-only payload of an explainer component (ValueError if bad)."""
    if spec is None:
        raise ValueError("explainer needs an explainer spec")
    ranges = (spec.x_min, spec.x_max, spec.y_min, spec.y_max)
    if not all(v is None or math.isfinite(v) for v in ranges) or not spec.x_min < spec.x_max:
        raise ValueError("explainer needs finite x_min < x_max")
    if spec.y_min is not None and spec.y_max is not None and not spec.y_min < spec.y_max:
        raise ValueError("explainer needs y_min < y_max")
    parameters, start = _parameters(spec)
    if not 1 <= len(spec.layers) <= MAX_LAYERS or len(spec.readouts) > MAX_READOUTS:
        raise ValueError(f"explainer takes 1 to {MAX_LAYERS} layers, {MAX_READOUTS} readouts")
    kinds = [layer.kind for layer in spec.layers]
    drawn = [k for k in kinds if k not in FIXED]
    if not drawn:
        raise ValueError("explainer needs a layer besides markers and levels")
    if set(drawn) & INDEXED and len(drawn) > 1:
        raise ValueError("series and intervals are drawn alone (with markers and levels)")
    check = _Checker(spec, start)
    readouts = [
        {
            "label": _text(r.label, "readout label", 60),
            "tree": check.fixed(r.expression, "readout", "expression"),
        }
        for r in spec.readouts
    ]
    return {
        "x_label": _text(spec.x_label, "x_label", 40),
        "y_label": _text(spec.y_label, "y_label", 40),
        "x_min": spec.x_min,
        "x_max": spec.x_max,
        "y_min": spec.y_min,
        "y_max": spec.y_max,
        "parameters": parameters,
        "layers": [check.layer(layer) for layer in spec.layers],
        "readouts": readouts,
    }


def explainer_text(payload: dict) -> list[str]:
    """Visible labels and readout values at the starting values (for leak checks)."""
    start = {p["name"]: p["value"] for p in payload["parameters"]}
    parts = [payload["x_label"], payload["y_label"]]
    parts += [p["label"] for p in payload["parameters"]]
    parts += [layer["label"] for layer in payload["layers"]]
    for readout in payload["readouts"]:
        value = evaluate(readout["tree"], start)
        parts.append(f"{readout['label']} {value:g} {value:.4g} {round(value, 2):g}")
    return parts
