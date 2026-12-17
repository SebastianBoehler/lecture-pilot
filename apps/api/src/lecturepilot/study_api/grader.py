"""The rubric grader: one structured call per attempt for the criteria a check cannot settle.

Deterministic checks (`grade_settle`) run first and decide only the criteria they prove; the
model judges the rest, each criterion once, with `met | unmet | unclear | not_elicited`. A
`met` judgement must be located: a quote that occurs in the typed answer or a region on an
attached image. An unlocated `met` becomes `unclear` (credit withheld), never a pass. One
named error with severity and one correction instruction; `uncertain` for the whole answer.
No tools.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

from lecturepilot.llm.provider_json_schema import provider_json_schema
from lecturepilot.study.items import Item
from lecturepilot.study_api.answers import StoredAnswer
from lecturepilot.study_api.grade_settle import Settlement
from lecturepilot.study_api.item_wire import has_steps
from lecturepilot.study_api.model_seam import StudyCall


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegionOut(_Out):
    image: int
    box: list[float] | None


class VerdictOut(_Out):
    criterion_id: str
    outcome: Literal["met", "unmet", "unclear", "not_elicited"]
    quote: str | None
    region: RegionOut | None


class GradeOut(_Out):
    verdicts: list[VerdictOut]
    named_error: str | None
    error_severity: Literal["minor", "major", "conceptual"] | None
    correction_hint: str | None
    uncertain: bool


INSTRUCTIONS = """You grade one learner answer against the item's rubric (idea units).
- Judge exactly the criteria you are asked to judge, each once. outcome: met only if the
  answer clearly shows that idea unit; unmet if it is missing or wrong; unclear if you cannot
  tell; not_elicited if the task as given never asked for it (the rubric demands more than
  the task's wording: a further purpose, example or formula the task did not request). A
  not_elicited criterion neither earns nor costs credit.
- Locate every met judgement: quote the shortest phrase of the typed answer that shows it,
  or for a handwritten answer give region {image: 0-based image index, box: [x0, y0, x1, y1]
  as fractions of the image, or null}. Unlocated judgements earn no credit.
- Criteria already decided by an exact check are listed as context: do not judge them.
- If any criterion you judge is unmet, name the main error in a few words (named_error), its
  severity (minor slip, major error, conceptual misunderstanding) and ONE concrete instruction
  to fix the first faulty step (correction_hint, Markdown, no full solution). The correction
  is typed: for a sketch or diagram, ask the learner to describe in words what to draw.
- uncertain: true when the handwriting is unreadable, the answer is ambiguous, or you are
  between two verdicts on a criterion that matters. Never guess generously.
- The reference is private grading data: do not reveal more of it than the hint needs.
- When the course's teaching pages are given, they are authoritative for definitions and
  notation: an idea unit stated in agreement with them is met even if worded differently
  from the rubric; one that contradicts them is unmet."""


def grade_context(item: Item, teaching: str = "") -> str:
    """Stable per item revision: goes before the cache boundary. `teaching`: the course's own
    pages on the item's topics (`grade_teaching.teaching_context`)."""
    lines = [f"Item {item.id} (form: {item.form})", "", "Task:", item.stem]
    lines += [f"({s.label}) {s.stem}" for s in item.subparts]
    if item.form == "mcq":
        lines += ["", "Options:", *(f"{c.id}: {c.text}" for c in item.choices)]
        key = next((c for c in item.choices if c.id == item.private.mcq_key), None)
        if key:
            lines.append(f"Correct option: {key.id}: {key.text}")
    if item.private.numeric_answer is not None:
        unit = f" {item.private.answer_unit}" if item.private.answer_unit else ""
        lines.append(f"Correct numeric answer: {item.private.numeric_answer}{unit}")
    if item.private.answer_expression:
        lines.append(f"Correct final expression: {item.private.answer_expression}")
    if has_steps(item):
        lines.append("Correct order of the steps: " + ", ".join(item.private.step_order or []))
    if item.private.reference or item.private.worked_solution:
        lines += ["", "Reference solution:", item.private.reference or item.private.worked_solution]
    lines += ["", "Rubric:"]
    lines += [
        f"- {c.id} ({c.points:g} pt{'' if c.required else ', optional'}): {c.text}"
        for c in item.private.criteria
    ]
    if teaching:
        lines += ["", "How this course teaches the topic:", teaching]
    return "\n".join(lines)


def grade_call(
    item: Item,
    answer: StoredAnswer,
    images: list[tuple[bytes, str]],
    printed: list[tuple[int, str, str, str]] | None = None,
    settled: Settlement | None = None,
    ordered: list[str] | None = None,
    teaching: str = "",
    shown_steps: str = "",
) -> StudyCall:
    """`printed`: a paper attempt's step numbers as printed on its sheet (the photo may show
    only numbers); `ordered`: a browser attempt's steps in the learner's order. These and
    `settled` are attempt-specific, so they go after the cache boundary. The model judges
    exactly the criteria `settled` leaves open."""
    decided = settled.verdicts if settled else {}
    ids = {c.id for c in item.private.criteria if c.id not in decided}
    typed = answer.markdown.strip()
    chosen = next((c.text for c in item.choices if c.id == answer.choice), None)
    submitted = [typed, answer.numeric or "", chosen or "", *(ordered or [])]

    def check(output: dict) -> dict:
        parsed = GradeOut.model_validate(output)
        seen = [v.criterion_id for v in parsed.verdicts]
        if sorted(seen) != sorted(ids):
            raise ValueError(f"judge exactly these criteria once each: {sorted(ids)}")
        missed = any(v.outcome == "unmet" for v in parsed.verdicts)
        if missed and not (parsed.named_error and parsed.error_severity and parsed.correction_hint):
            raise ValueError(
                "when a criterion is unmet, give named_error, error_severity and correction_hint"
            )
        result = parsed.model_dump()
        result["verdicts"] = [_located(v, submitted, len(images)) for v in result["verdicts"]]
        return result

    parts = []
    if shown_steps:
        parts.append("Already shown by the lesson (not the learner's answer):\n" + shown_steps)
    if answer.choice:
        parts.append(f"Chosen option: {answer.choice}" + (f": {chosen}" if chosen else ""))
    if answer.numeric:
        parts.append(f"Final answer: {answer.numeric}")
    if typed:
        parts.append("Typed answer:\n" + typed)
    if images:
        parts.append(f"Handwritten answer: {len(images)} image(s) attached (index 0 first).")
    if ordered:
        parts.append("Steps in the learner's order:\n" + "\n".join(ordered))
    if printed:
        lines = [f"({n}) = step {label}: {text}" for n, _, label, text in printed]
        parts.append("Step numbers as printed on this learner's sheet:\n" + "\n".join(lines))
    if decided:
        lines = [f"- {cid}: {v['outcome']}" for cid, v in sorted(decided.items())]
        parts.append("Decided by an exact check (context only):\n" + "\n".join(lines))
    parts.append("Judge exactly: " + ", ".join(sorted(ids)))
    return StudyCall(
        stage="study.grade",
        instructions=INSTRUCTIONS
        + (
            "\nThe learner completes only the missing step. Mark criteria already supplied by "
            "the lesson not_elicited. Never credit shown steps as learner work."
            if shown_steps
            else ""
        ),
        context=grade_context(item, teaching),
        prompt="Learner answer:\n\n" + ("\n\n".join(parts) or "(empty)"),
        schema=provider_json_schema(GradeOut),
        images=tuple(images),
        validate=check,
        tier="grading",
    )


def _located(verdict: dict, submitted: list[str], image_count: int) -> dict:
    """Keep only verifiable locations: a quote with some word content that occurs in a
    submitted field (typed answer, final answer, chosen option, step order). An unlocated
    `met` becomes `unclear`."""
    quote, region = verdict["quote"], verdict["region"]
    if not _quoted(quote, submitted):
        quote = None
    if region is not None and not _valid_region(region, image_count):
        region = None
    if region is not None and region["box"] is not None:
        region = {**region, "box": tuple(region["box"])}  # the event's strict 4-tuple
    outcome = verdict["outcome"]
    basis = "quote" if quote else ("region" if region else "judgement")
    if outcome == "met" and basis == "judgement":
        outcome = "unclear"
    return {**verdict, "outcome": outcome, "quote": quote, "region": region, "basis": basis}


def _valid_region(region: dict, image_count: int) -> bool:
    if not 0 <= region["image"] < image_count:
        return False
    box = region["box"]
    if box is None:
        return True
    return len(box) == 4 and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1


def graded_fields(output: dict, model: str, settled: Settlement | None = None) -> dict:
    verdicts = [
        {
            "id": v["criterion_id"],
            "met": v["outcome"] == "met",
            "quote": v["quote"],
            "outcome": v["outcome"],
            "basis": v["basis"],
            "region": v["region"],
        }
        for v in output["verdicts"]
    ]
    decided = list(settled.verdicts.values()) if settled else []
    own_error = output["named_error"] and any(v["outcome"] == "unmet" for v in output["verdicts"])
    error = output if own_error or not settled else vars(settled)
    return {
        "grader": "model",
        "model": model,
        "criteria_verdicts": decided + verdicts,
        "named_error": error["named_error"],
        "error_severity": error["error_severity"],
        "correction_hint": error["correction_hint"],
        "uncertain": output["uncertain"],
    }


def _quoted(quote: str | None, submitted: list[str]) -> bool:
    needle = _norm(quote or "")
    if not any(ch.isalnum() for ch in needle):
        return False
    return any(needle in _norm(field) for field in submitted if field.strip())


MATH_DELIMITERS = re.compile(r"\\[()\[\]]|\$+")


def _norm(text: str) -> str:
    """Whitespace, case and math delimiters (`\\(`, `\\[`, `$`) never decide a match."""
    return " ".join(MATH_DELIMITERS.sub(" ", text).split()).casefold()
