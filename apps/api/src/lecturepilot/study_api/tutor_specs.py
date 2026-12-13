"""Tool schemas shared by the text tutor (pydantic-ai) and the voice tutor (Realtime).

Kept stable and ordered so they sit in the cached prefix of every request.
"""

from __future__ import annotations


def _spec(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    }


_TEXT = {"type": "string"}
_NUMBER = {"type": "number"}
_PAGE = {"type": "integer", "minimum": 1}

SPECS = {
    "search_pages": _spec(
        "search_pages",
        "Search the open course pages. Returns material digests, page numbers and excerpts.",
        {"query": _TEXT},
        ["query"],
    ),
    "read_page": _spec(
        "read_page",
        "Read one page of an open course file by material digest and 1-based page.",
        {"material_digest": _TEXT, "page": _PAGE},
        ["material_digest", "page"],
    ),
    "focus": _spec(
        "focus",
        "Bring a section (section-<n>) or component of the lesson on screen into view.",
        {"target": _TEXT},
        ["target"],
    ),
    "highlight": _spec(
        "highlight",
        "Mark an exact short phrase of plain prose (no formulas) inside one lesson section "
        "or component on screen. occurrence picks the n-th match (default 1).",
        {"block_id": _TEXT, "quote": _TEXT, "occurrence": {"type": "integer", "minimum": 1}},
        ["block_id", "quote"],
    ),
    "open_page": _spec(
        "open_page",
        "Show one open course page (slide, script, sheet) to the learner in a viewer.",
        {"material_digest": _TEXT, "page": _PAGE},
        ["material_digest", "page"],
    ),
    "show_plot": _spec(
        "show_plot",
        "Plot y = f(x) for the learner. Grammar: numbers, x, a, b, c, pi, e, + - * / ^, "
        "sin cos tan tanh exp log sqrt abs max min; explicit * (2*x, not 2x). Give values "
        "for parameters a, b, c that the expression uses.",
        {
            "expression": _TEXT,
            "x_min": _NUMBER,
            "x_max": _NUMBER,
            "parameters": {
                "type": "object",
                "properties": {"a": _NUMBER, "b": _NUMBER, "c": _NUMBER},
                "additionalProperties": False,
            },
            "title": _TEXT,
            "x_label": _TEXT,
            "y_label": _TEXT,
        },
        ["expression", "x_min", "x_max"],
    ),
    "open_lesson": _spec(
        "open_lesson",
        "Navigate the learner to the existing lesson of another concept (by concept id).",
        {"concept_id": _TEXT},
        ["concept_id"],
    ),
    "remember_learner": _spec(
        "remember_learner",
        "Save one sentence the learner told you about themselves for later lessons and tutoring: "
        "a gap in prior knowledge, their background, or how they want things explained. Their "
        "language, their meaning; never course content, answers or grades.",
        {"note": _TEXT},
        ["note"],
    ),
}
PAGE_TOOLS = ("search_pages", "read_page", "remember_learner")
CANVAS_TOOLS = ("focus", "highlight", "open_page", "show_plot", "open_lesson")
