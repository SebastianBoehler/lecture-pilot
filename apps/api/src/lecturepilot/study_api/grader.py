"""Grading decisions: deterministic checks first, else one rubric call with named errors.

Deterministic: MCQ shown with its choices (key match), numeric answers (tolerance), ordering
items (exact step order). Everything else, an MCQ shown without choices, a numeric answer
given as working, and paper photos go to the model: per-criterion verdicts with quotes, one
named error with severity and one correction instruction, and an `uncertain` flag. No tools.
"""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, ConfigDict

from lecturepilot.llm.provider_json_schema import provider_json_schema
from lecturepilot.study.items import Item
from lecturepilot.study_api.answers import StoredAnswer
from lecturepilot.study_api.item_wire import canonical_steps, has_steps
from lecturepilot.study_api.model_seam import StudyCall

DEFAULT_RELATIVE_TOLERANCE = 0.005  # heuristic for rounded exam answers; item tolerance wins


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VerdictOut(_Out):
    criterion_id: str
    met: bool
    quote: str | None


class GradeOut(_Out):
    verdicts: list[VerdictOut]
    named_error: str | None
    error_severity: Literal["minor", "major", "conceptual"] | None
    correction_hint: str | None
    uncertain: bool


def parse_number(text: str) -> float | None:
    value = text.strip().replace("−", "-").replace(" ", "")
    if re.fullmatch(r"-?\d+,\d+", value):
        value = value.replace(",", ".")
    try:
        if re.fullmatch(r"-?\d+/\d+", value):
            return float(Fraction(value))
        return float(value)
    except (ValueError, ZeroDivisionError):
        return None


def deterministic(item: Item, attempt_id: str, variant: str, answer: StoredAnswer) -> dict | None:
    """Fields of a deterministic `graded` event, or None when a model must grade. A number or
    an order proves one idea unit: it decides a single-criterion rubric only, and a rubric
    that also asks for method or reasoning goes to the model, typed working included."""
    ids = [c.id for c in item.private.criteria]
    single = len(ids) == 1 and not answer.markdown.strip()
    if item.form == "mcq" and variant == "standard" and answer.choice:
        correct = answer.choice == item.private.mcq_key
        explanations = item.private.option_explanations or {}
        return _fields(
            ids,
            correct,
            None if correct else f"Chose distractor {answer.choice}",
            "major",
            explanations.get(answer.choice) or "Compare your choice with the correct option.",
        )
    if item.form == "numeric" and answer.numeric and not answer.images and single:
        given, expected = parse_number(answer.numeric), item.private.numeric_answer
        if given is None or expected is None:
            return None
        tolerance = item.private.tolerance
        if tolerance is None:
            tolerance = max(1e-9, abs(expected) * DEFAULT_RELATIVE_TOLERANCE)
        correct = abs(given - expected) <= tolerance
        hint = "Recompute step by step and compare each intermediate value with the reference."
        return _fields(ids, correct, None if correct else "Wrong numeric result", "major", hint)
    if has_steps(item) and answer.ordering and single:
        correct = answer.ordering == canonical_steps(item, attempt_id)
        hint = "Find the first step that depends on a step you placed after it."
        return _fields(ids, correct, None if correct else "Steps out of order", "major", hint)
    return None


def _fields(ids, correct: bool, error, severity, hint) -> dict:
    return {
        "grader": "deterministic",
        "criteria_verdicts": [{"id": i, "met": correct, "quote": None} for i in ids],
        "named_error": error,
        "error_severity": None if correct else severity,
        "correction_hint": None if correct else hint,
        "uncertain": False,
    }


INSTRUCTIONS = """You grade one learner answer against the item's rubric (idea units).
- Judge every listed criterion exactly once: met only if the answer clearly shows that idea
  unit; quote the shortest phrase of the learner's answer that shows it (null if none or if
  the answer is handwritten in the images).
- If any criterion is not met, name the main error in a few words (named_error), its severity
  (minor slip, major error, conceptual misunderstanding) and ONE concrete instruction to fix
  the first faulty step (correction_hint, Markdown, no full solution).
- uncertain: true when the handwriting is unreadable, the answer is ambiguous, or you are
  between two verdicts on a criterion that matters. Never guess generously.
- The reference is private grading data: do not reveal more of it than the hint needs."""


def grade_context(item: Item) -> str:
    """Stable per item revision: goes before the cache boundary."""
    lines = [f"Item {item.id} (form: {item.form})", "", "Task:", item.stem]
    lines += [f"({s.label}) {s.stem}" for s in item.subparts]
    if item.form == "mcq":
        lines += ["", "Options:", *(f"{c.id}: {c.text}" for c in item.choices)]
        key = next((c for c in item.choices if c.id == item.private.mcq_key), None)
        if key:
            lines.append(f"Correct option: {key.id}: {key.text}")
    if item.private.numeric_answer is not None:
        lines.append(f"Correct numeric answer: {item.private.numeric_answer}")
    if has_steps(item):
        lines.append("Correct order of the steps: " + ", ".join(item.private.step_order or []))
    if item.private.reference or item.private.worked_solution:
        lines += ["", "Reference solution:", item.private.reference or item.private.worked_solution]
    lines += ["", "Rubric:"]
    lines += [f"- {c.id} ({c.points:g} pt): {c.text}" for c in item.private.criteria]
    return "\n".join(lines)


def grade_call(
    item: Item,
    answer: StoredAnswer,
    images: list[tuple[bytes, str]],
    printed: list[tuple[int, str, str, str]] | None = None,
) -> StudyCall:
    """`printed`: a paper attempt's step numbers as printed on its sheet (the photo may show
    only numbers); it is attempt-specific, so it goes after the cache boundary."""
    ids = {c.id for c in item.private.criteria}
    typed = answer.markdown.strip()

    def check(output: dict) -> dict:
        parsed = GradeOut.model_validate(output)
        seen = [v.criterion_id for v in parsed.verdicts]
        if sorted(seen) != sorted(ids):
            raise ValueError(f"judge exactly these criteria once each: {sorted(ids)}")
        missed = any(not v.met for v in parsed.verdicts)
        if missed and not (parsed.named_error and parsed.error_severity and parsed.correction_hint):
            raise ValueError(
                "when a criterion is not met, give named_error, error_severity and correction_hint"
            )
        result = parsed.model_dump()
        for verdict in result["verdicts"]:
            quote = verdict["quote"]
            shown = bool(quote) and bool(typed) and _norm(quote) in _norm(typed)
            if quote and not shown:
                verdict["quote"] = None  # only verifiable quotes are kept
            if verdict["met"] and not shown and not images:
                result["uncertain"] = True  # an affirmative verdict without visible support
        return result

    parts = []
    if answer.choice:
        parts.append(f"Chosen option: {answer.choice}")
    if answer.numeric:
        parts.append(f"Numeric answer: {answer.numeric}")
    if typed:
        parts.append("Typed answer:\n" + typed)
    if images:
        parts.append(f"Handwritten answer: {len(images)} image(s) attached.")
    if printed:
        lines = [f"({n}) = step {label}: {text}" for n, _, label, text in printed]
        parts.append("Step numbers as printed on this learner's sheet:\n" + "\n".join(lines))
    return StudyCall(
        stage="study.grade",
        instructions=INSTRUCTIONS,
        context=grade_context(item),
        prompt="Learner answer:\n\n" + ("\n\n".join(parts) or "(empty)"),
        schema=provider_json_schema(GradeOut),
        images=tuple(images),
        validate=check,
    )


def graded_fields(output: dict, model: str) -> dict:
    return {
        "grader": "model",
        "model": model,
        "criteria_verdicts": [
            {"id": v["criterion_id"], "met": v["met"], "quote": v["quote"]}
            for v in output["verdicts"]
        ],
        "named_error": output["named_error"],
        "error_severity": output["error_severity"],
        "correction_hint": output["correction_hint"],
        "uncertain": output["uncertain"],
    }


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()
