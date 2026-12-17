"""Rubric assembly: semantic criterion ids, checked facets and validated final answers.

A criterion id is a digest of its normalised text, so re-ingesting an unchanged rubric keeps
its ids and a criterion whose meaning changes gets a new one (positional `k1, k2` ids are
retired for new items; stored items keep theirs). Model-suggested metadata is checked
against the task form: only a form with an answer key (choice, number, expression, order)
has `result` criteria, and each form admits only the facets it can show.
"""

from __future__ import annotations

import hashlib

from lecturepilot.study.items import RubricCriterion
from lecturepilot.study.math_parse import MathInputError, parse

ALL = frozenset({"recall", "explain", "apply", "transfer", "discriminate"})
FORM_FACETS = {
    "recall": frozenset({"recall"}),
    "explain": frozenset({"explain", "discriminate"}),
    "mcq": frozenset({"recall", "explain", "apply", "discriminate"}),
}
FORM_DEFAULT = {"recall": "recall", "explain": "explain", "mcq": "recall"}
KEYED_FORMS = frozenset({"mcq", "numeric", "ordering"})


def criterion_id(text: str, taken: set[str]) -> str:
    norm = " ".join(text.split())  # case is meaning in notation (mW vs MW)
    base = "c-" + hashlib.sha256(norm.encode("utf-8")).hexdigest()[:10]
    cid, n = base, 1
    while cid in taken:
        n += 1
        cid = f"{base}-{n}"
    taken.add(cid)
    return cid


def rubric(
    raw: list[dict], form: str, concept_ids: list[str], keyed: bool
) -> list[RubricCriterion]:
    """Criteria from a criteria call. `keyed`: the item has a deterministic final answer."""
    taken: set[str] = set()
    allowed = FORM_FACETS.get(form, ALL)
    concept = concept_ids[0] if len(concept_ids) == 1 else None
    out = []
    for c in raw:
        facet = c.get("facet")
        if facet not in allowed:
            facet = FORM_DEFAULT.get(form, "apply") if facet else None
        check = c.get("check")
        if check == "result" and not keyed:
            check = "reasoning"
        out.append(
            RubricCriterion(
                id=criterion_id(c["text"], taken),
                text=c["text"].strip(),
                points=float(c["points"]),
                check=check,
                facet=facet,
                concept_id=concept or c.get("concept_id") if facet else None,
                required=c.get("required", True) or not any(r.get("required", True) for r in raw),
            )
        )
    return out


def final_expression(text: str | None) -> str | None:
    """A reference expression only when our own restricted grammar can read it."""
    if not text or not text.strip():
        return None
    try:
        parse(text)
    except MathInputError:
        return None
    return text.strip()


def answer_unit(text: str | None) -> str | None:
    """The reference unit as written. An unreadable unit is kept (never dropped: a bare
    number would then pass); the exact check defers it to the rubric grader."""
    if not text or not text.strip():
        return None
    return text.strip()


def is_keyed(form: str, expression: str | None) -> bool:
    return form in KEYED_FORMS or expression is not None
