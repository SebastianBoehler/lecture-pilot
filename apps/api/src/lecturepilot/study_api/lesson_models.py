"""Lesson output schema, version-1 component payloads and the lesson wire shape."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from lecturepilot.study.items import Item
from lecturepilot.study_api.item_wire import AnchorView, Wire
from lecturepilot.study_api.plot_expression import (
    PlotExpressionError,
    parameters_used,
    parse_plot_expression,
)

ITEM_FORMS = {
    "mcq_check": {"mcq"},
    "numeric_answer": {"numeric"},
    "ordering": {"ordering"},
    "formula_answer": {"free_response", "derivation", "explain", "recall"},
    "faded_worked_example": {"free_response", "derivation", "numeric", "explain"},
}
ComponentType = Literal[
    "mcq_check",
    "numeric_answer",
    "formula_answer",
    "ordering",
    "faded_worked_example",
    "predict_reveal",
    "function_plot",
    "step_trace",
]


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StepOut(_Out):
    title: str
    text: str


class SectionOut(_Out):
    heading: str
    markdown: str


class ComponentOut(_Out):
    after_section: int  # 0-based index of the section it follows (one past the end: last)
    type: ComponentType
    title: str | None
    prompt: str | None
    item_id: str | None
    reveal: str | None
    expression: str | None  # function_plot: y = f(x) in the plot grammar
    a: float | None
    b: float | None
    c: float | None
    steps: list[StepOut]


class SourceOut(_Out):
    material_digest: str
    page: int


class LessonOut(_Out):
    # Counts are checked in `lessons.assemble`, not as schema bounds strict modes reject.
    sections: list[SectionOut]
    components: list[ComponentOut]
    sources: list[SourceOut]


class LessonView(Wire):
    concept_id: str
    markdown: str
    generated_at: datetime
    sources: list[AnchorView]
    item_ids: list[str]


def component_payload(component: ComponentOut, items: dict[str, Item]) -> dict:
    """Validate one component and return its version-1 fence payload (ValueError if bad)."""
    kind = component.type
    data: dict
    if kind in ITEM_FORMS:
        item = items.get(component.item_id or "")
        if item is None or item.form not in ITEM_FORMS[kind]:
            raise ValueError(f"{kind} needs item_id of a listed {sorted(ITEM_FORMS[kind])} item")
        data = {"item_id": item.id}
        if kind == "faded_worked_example":
            if component.steps:
                data["steps"] = [s.model_dump() for s in component.steps]
            elif not component.prompt:
                raise ValueError("faded_worked_example needs steps or a prompt")
    elif kind == "predict_reveal":
        if not component.reveal or not component.prompt:
            raise ValueError("predict_reveal needs a prompt and a reveal")
        data = {"reveal": component.reveal}
    elif kind == "function_plot":
        try:
            tree = parse_plot_expression(component.expression or "")
        except PlotExpressionError as error:
            raise ValueError(f"function_plot expression: {error}") from error
        values = {"a": component.a, "b": component.b, "c": component.c}
        used = parameters_used(tree)
        if not all(values[p] is not None and math.isfinite(values[p]) for p in used):
            raise ValueError(f"function_plot needs finite values for {', '.join(used)}")
        data = {
            "expression": component.expression.strip(),
            "tree": tree,
            "parameters": {p: values[p] for p in used},
        }
    else:
        if not component.steps:
            raise ValueError("step_trace needs steps")
        data = {"steps": [s.model_dump() for s in component.steps]}
    key = f"{kind}\0{data.get('item_id') or component.title or component.prompt or ''}"
    payload = {
        "version": 1,
        "id": "c-" + hashlib.sha256(key.encode()).hexdigest()[:10],
        "type": kind,
        "data": data,
    }
    if component.title:
        payload["title"] = component.title
    if component.prompt:
        payload["prompt"] = component.prompt
    return payload


def fence(payload: dict) -> str:
    return ":::component\n" + json.dumps(payload, ensure_ascii=False) + "\n:::"
