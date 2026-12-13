"""Topic posters: one tool-free structured call that picks a typed visual for a concept.

Context: the concept and up to six open course pages that anchor it, never sealed, solution
or past-exam pages, and no exercise. The server validates the chosen visual type and its
data (bounded sizes, finite numbers, the plot grammar of `plot_expression.py`, safe TeX) and
rejects any visible text that copies a reference solution or names an answer of the topic's
items. Posters are shown only beside teaching, never before a check.
"""

from __future__ import annotations

import math
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

from lecturepilot.canvas.canvas_math import math_block_error
from lecturepilot.llm.provider_json_schema import provider_json_schema
from lecturepilot.study.ingest.artifacts import language_line
from lecturepilot.study.items import Item
from lecturepilot.study_api.help_content import leaks, names_expression
from lecturepilot.study_api.lessons import Excerpt
from lecturepilot.study_api.model_seam import StudyCall
from lecturepilot.study_api.plot_expression import (
    PlotExpressionError,
    parameters_used,
    parse_plot_expression,
)

POSTER_PROMPT = "poster-v3"
_NODE_ID = re.compile(r"[A-Za-z0-9_-]{1,24}")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
VisualType = Literal["function_plot", "steps", "bars", "flow", "timeline", "formula", "typographic"]

INSTRUCTIONS = """You design one bold, poster-like visual that shows the core idea of a course topic at
a glance. Choose the type that carries the idea best:
- function_plot: a curve y = f(x) over [x_min, x_max]; expression uses + - * / ^, numbers, x,
  pi, e, sin cos tan tanh exp log sqrt abs, max(u, v), min(u, v), explicit * and no
  parameters;
- steps: a cumulative step function through 2 to 12 points with increasing x (e.g. the
  distribution function F of a discrete variable);
- bars: 2 to 10 labelled values (e.g. the probabilities P(X = k) of single values),
  cumulative when they show a running total;
- flow: 2 to 8 short labelled nodes joined by edges; layout line (a process, pipeline or
  queue), cycle (a loop) or tree (a hierarchy or classification);
- timeline: 2 to 8 events in order, each with a short when;
- formula: the topic's one defining formula in LaTeX (no $ delimiters);
- typographic: when no visual adds meaning.
A discrete variable (counts, trials, categories) is never a function_plot: use steps or
bars. Use a simple illustrative example of your own. Never use the numbers, data or answers of a
course exercise. All labels are short and in the course language. caption: one sentence of
at most 140 characters saying what the visual shows. Leave fields of other types null or
empty."""


class Point(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: float
    y: float


class Bar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    value: float


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    label: str


class Edge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_node: str
    to_node: str
    label: str | None


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    when: str
    label: str


class PosterOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: VisualType
    caption: str
    expression: str | None
    x_min: float | None
    x_max: float | None
    x_label: str | None
    y_label: str | None
    points: list[Point]
    bars: list[Bar]
    cumulative: bool | None
    nodes: list[Node]
    edges: list[Edge]
    layout: Literal["line", "cycle", "tree"] | None
    events: list[Event]
    tex: str | None


def _short(text: str | None, limit: int, what: str) -> str:
    value = " ".join((text or "").split())
    if not value or len(value) > limit or "<" in value:
        raise ValueError(f"{what} needs 1 to {limit} characters of plain text")
    return value


def _finite(*values: float) -> None:
    if not all(math.isfinite(v) and abs(v) <= 1e6 for v in values):
        raise ValueError("numbers must be finite and moderate")


def _axes(out: PosterOut) -> dict:
    return {
        "x_label": _short(out.x_label, 24, "x_label"),
        "y_label": _short(out.y_label, 24, "y_label"),
    }


def visual_of(out: PosterOut) -> dict:
    """The typed visual (ValueError names what to fix)."""
    kind = out.type
    if kind == "function_plot":
        try:
            tree = parse_plot_expression(out.expression or "")
        except PlotExpressionError as error:
            raise ValueError(f"expression: {error}") from error
        if parameters_used(tree):
            raise ValueError("a poster plot takes no parameters")
        if out.x_min is None or out.x_max is None:
            raise ValueError("function_plot needs x_min and x_max")
        _finite(out.x_min, out.x_max)
        if not out.x_min < out.x_max:
            raise ValueError("x_min must be below x_max")
        return {"type": kind, "expression": out.expression, "tree": tree, "parameters": {},
                "x_min": out.x_min, "x_max": out.x_max, **_axes(out)}  # fmt: skip
    if kind == "steps":
        xs = [p.x for p in out.points]
        _finite(*xs, *(p.y for p in out.points))
        if not 2 <= len(xs) <= 12 or any(b <= a for a, b in zip(xs, xs[1:])):
            raise ValueError("steps needs 2 to 12 points with increasing x")
        return {"type": kind, "points": [p.model_dump() for p in out.points], **_axes(out)}
    if kind == "bars":
        if not 2 <= len(out.bars) <= 10:
            raise ValueError("bars needs 2 to 10 bars")
        _finite(*(b.value for b in out.bars))
        bars = [{"label": _short(b.label, 24, "bar label"), "value": b.value} for b in out.bars]
        return {"type": kind, "bars": bars, "cumulative": bool(out.cumulative)}
    if kind == "flow":
        return {"type": kind, **_flow(out)}
    if kind == "timeline":
        if not 2 <= len(out.events) <= 8:
            raise ValueError("timeline needs 2 to 8 events")
        events = [
            {"when": _short(e.when, 20, "when"), "label": _short(e.label, 48, "event label")}
            for e in out.events
        ]
        return {"type": kind, "events": events}
    if kind == "formula":
        tex = (out.tex or "").strip()
        if not 1 <= len(tex) <= 160 or "$" in tex:
            raise ValueError("tex must be one formula of at most 160 characters without $")
        if error := math_block_error(tex):
            raise ValueError(f"tex is not a safe formula: {error}")
        return {"type": kind, "tex": tex}
    return {"type": "typographic"}


def _flow(out: PosterOut) -> dict:
    ids = [n.id for n in out.nodes]
    if not 2 <= len(ids) <= 8 or len(set(ids)) != len(ids) or len(out.edges) > 12:
        raise ValueError("flow needs 2 to 8 distinct nodes and at most 12 edges")
    if not all(_NODE_ID.fullmatch(i) for i in ids):
        raise ValueError("node ids are 1 to 24 letters, digits, - or _")
    pairs = [(e.from_node, e.to_node) for e in out.edges]
    if any(a not in ids or b not in ids or a == b for a, b in pairs):
        raise ValueError("edges must join two different listed nodes")
    layout = out.layout or "line"
    if layout == "tree" and len({b for _, b in pairs}) != len(pairs):
        raise ValueError("in a tree every node has at most one parent")
    nodes = [{"id": n.id, "label": _short(n.label, 32, "node label")} for n in out.nodes]
    edges = [
        {"from": e.from_node, "to": e.to_node,
         "label": _short(e.label, 24, "edge label") if e.label else None}
        for e in out.edges
    ]  # fmt: skip
    return {"nodes": nodes, "edges": edges, "layout": layout}


def _rendered(visual: dict, caption: str) -> tuple[list[str], list[float]]:
    """Every text field and number the poster renders, kept apart so each is checked alone."""
    texts = [caption, visual.get("x_label"), visual.get("y_label"), visual.get("tex")]
    texts += [visual.get("expression")]
    numbers = [visual.get("x_min"), visual.get("x_max")]
    numbers += [v for p in visual.get("points", []) for v in (p["x"], p["y"])]
    for bar in visual.get("bars", []):
        texts.append(bar["label"])
        numbers.append(bar["value"])
    texts += [n["label"] for n in visual.get("nodes", [])]
    texts += [e["label"] for e in visual.get("edges", [])]
    texts += [f"{e['when']} {e['label']}" for e in visual.get("events", [])]
    return [t for t in texts if t], [n for n in numbers if n is not None]


def _numbers_in(text: str) -> list[float]:
    found = []
    for match in _NUMBER.finditer(text):
        raw = match.group(0)
        found += [float(part) for part in re.split(r"[.,]", raw) if part]  # "2,5" as a list
        found.append(float(raw.replace(",", ".")))
    return found


_ANSWER_CUE = r"(?:answer|result|solution|antwort|ergebnis|lösung|loesung)"


def poster_leaks(texts: list[str], numbers: list[float], item: Item) -> bool:
    """Whether a rendered field names a private answer of an item."""
    answer = item.private.numeric_answer
    trivial = answer in (0, 1)  # as axis values or constants, 0 and 1 reveal nothing
    if answer is not None and not trivial:
        seen = numbers + [n for t in texts for n in _numbers_in(t)]
        if any(math.isclose(n, answer, rel_tol=1e-9, abs_tol=1e-12) for n in seen):
            return True
    if trivial:  # ...but a caption may still not state it as the result
        stated = re.compile(rf"{_ANSWER_CUE}\W+(?:\w+\W+){{0,4}}?{answer:g}(?![\d.,]\d)", re.I)
        if any(stated.search(t) for t in texts):
            return True
        item = item.model_copy(update={"private": item.private.model_copy(update={"numeric_answer": None})})  # fmt: skip
    key = next((c.text for c in item.choices if c.id == item.private.mcq_key), "")
    whole = re.compile(rf"(?<!\w){re.escape(key.strip())}(?!\w)", re.I) if key.strip() else None
    expression = item.private.answer_expression
    for text in texts:
        if leaks(text, item) or (item.form == "mcq" and whole and whole.search(text)):
            return True
        if expression and names_expression(text, expression):
            return True
    return False


def poster_call(title: str, summary: str, kind: str, language: str,
                excerpts: list[Excerpt], guarded: list[Item]) -> StudyCall:  # fmt: skip
    lines = [language_line(language), f"Topic: {title} ({kind})", summary, "", "Course excerpts:"]
    for e in excerpts:
        lines += [f"--- {e.path} page {e.page}", e.text]
    if not excerpts:
        lines.append("(none: rely on the topic summary)")

    def check(output: dict) -> dict:
        out = PosterOut.model_validate(output)
        caption = _short(out.caption, 160, "caption")
        visual = visual_of(out)
        texts, numbers = _rendered(visual, caption)
        if any(poster_leaks(texts, numbers, item) for item in guarded):
            raise ValueError(
                "the poster names an exercise answer or solution; use your own example"
            )
        return {"caption": caption, "visual": visual}

    return StudyCall(
        stage="study.poster",
        instructions=INSTRUCTIONS,
        context="\n".join(lines),
        prompt="Design the poster.",
        schema=provider_json_schema(PosterOut),
        validate=check,
        max_tokens=3_000,
        tier="utility",
    )
