"""Deterministic settlement: a key, number, expression or order decides only what it proves.

A check settles the rubric's one `result` criterion and nothing else: a lucky number never
verifies a derivation, and one key never settles two result criteria (which one it proves is
ambiguous, so the rubric grader judges them). A legacy rubric (no `check` metadata) is settled only when it has a
single criterion and no working was typed (the number or order is then the whole answer).
Criteria a check cannot prove stay open for the rubric grader; when no working exists at all,
open required criteria are unmet ("no working shown") and open optional ones not elicited.
Inconclusive or unreadable final answers leave the result criteria to the rubric grader too.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from lecturepilot.study.items import Item, RubricCriterion
from lecturepilot.study_api.answers import StoredAnswer
from lecturepilot.study_api.item_wire import canonical_steps, has_steps
from lecturepilot.study.math_check import check_expression, check_quantity

NO_WORKING = "No working shown"
_HINTS = {
    "choice": "Compare your choice with the correct option.",
    "number": "Recompute step by step and compare each intermediate value with the reference.",
    "order": "Find the first step that depends on a step you placed after it.",
    "working": "Write down the steps that lead to your result.",
}


@dataclass
class Settlement:
    verdicts: dict[str, dict] = field(default_factory=dict)  # criterion id -> verdict fields
    named_error: str | None = None
    error_severity: str | None = None
    correction_hint: str | None = None
    complete: bool = False

    def fields(self) -> dict:
        """The `graded` event fields of a complete deterministic settlement."""
        missed = any(not v["met"] for v in self.verdicts.values())
        return {
            "grader": "deterministic",
            "criteria_verdicts": list(self.verdicts.values()),
            "named_error": self.named_error if missed else None,
            "error_severity": self.error_severity if missed else None,
            "correction_hint": self.correction_hint if missed else None,
            "uncertain": False,
        }


def provable(item: Item, answer: StoredAnswer) -> list[RubricCriterion]:
    criteria = item.private.criteria
    explicit = [c for c in criteria if c.check == "result"]
    if explicit:
        return explicit if len(explicit) == 1 else []  # one key binds one criterion
    legacy = all(c.check is None for c in criteria) and len(criteria) == 1
    if legacy and (item.form == "mcq" or not (answer.markdown.strip() or answer.images)):
        return list(criteria)
    return []


def settle(item: Item, attempt_id: str, variant: str, answer: StoredAnswer) -> Settlement | None:
    """The deterministic part of the grade, or None when nothing can be settled."""
    targets = provable(item, answer)
    check = _result_check(item, attempt_id, variant, answer) if targets else None
    if check is None:
        return None
    correct, error, kind = check
    out = Settlement()
    for criterion in targets:
        out.verdicts[criterion.id] = _verdict(criterion.id, "met" if correct else "unmet")
    if not correct:
        out.named_error, out.error_severity, out.correction_hint = error, "major", _HINTS[kind]
        if kind == "choice":
            explanations = item.private.option_explanations or {}
            out.correction_hint = explanations.get(answer.choice or "") or out.correction_hint
    rest = [c for c in item.private.criteria if c.id not in out.verdicts]
    if rest and not (answer.markdown.strip() or answer.images):
        for criterion in rest:
            outcome = "unmet" if criterion.required else "not_elicited"
            out.verdicts[criterion.id] = _verdict(criterion.id, outcome)
        if correct and any(c.required for c in rest):
            out.named_error, out.error_severity = NO_WORKING, "major"
            out.correction_hint = _HINTS["working"]
        rest = []
    out.complete = not rest
    return out


def deterministic(item: Item, attempt_id: str, variant: str, answer: StoredAnswer) -> dict | None:
    """Fields of a complete deterministic `graded` event, or None when a model must grade."""
    settled = settle(item, attempt_id, variant, answer)
    return settled.fields() if settled is not None and settled.complete else None


def _verdict(criterion_id: str, outcome: str) -> dict:
    return {
        "id": criterion_id,
        "met": outcome == "met",
        "quote": None,
        "outcome": outcome,
        "basis": "deterministic",
    }


def _result_check(
    item: Item, attempt_id: str, variant: str, answer: StoredAnswer
) -> tuple[bool, str, str] | None:
    """(correct, named error, hint kind) of the final answer, or None when not decidable."""
    private = item.private
    if item.form == "mcq" and variant == "standard" and answer.choice:
        return answer.choice == private.mcq_key, f"Chose distractor {answer.choice}", "choice"
    if has_steps(item) and answer.ordering:
        correct = answer.ordering == canonical_steps(item, attempt_id)
        return correct, "Steps out of order", "order"
    final = (answer.numeric or "").strip()
    if not final:
        return None
    if item.form == "numeric" and private.numeric_answer is not None:
        result = check_quantity(
            final, private.numeric_answer, private.tolerance, private.answer_unit
        )
        error = {"missing unit": "Missing unit", "wrong unit or dimension": "Wrong unit"}
        named = error.get(result.reason, "Wrong numeric result")
    elif private.answer_expression:
        result = check_expression(final, private.answer_expression)
        named = "Final expression not equivalent"
    else:
        return None
    if result.result not in ("equal", "different"):
        return None  # unreadable or inconclusive: the rubric grader decides
    return result.result == "equal", named, "number"
