"""Deterministic checks for generated gap items. Failures carry fixed, content-free reasons."""

from __future__ import annotations

from typing import Literal

from lecturepilot.study.ingest.calls import Output
from lecturepilot.study.ingest.join import parse_number
from lecturepilot.study.ingest.notation import HOW_TO_WRITE, check_texts
from lecturepilot.study.ingest.tasks import ChoiceOut

GapForm = Literal["recall", "explain", "free_response", "derivation", "numeric", "mcq"]
APPLIED = {"free_response", "derivation", "numeric"}
GARBLED = f"garbled LaTeX (a control character or a doubled backslash): {HOW_TO_WRITE}"


class GapCriterionOut(Output):
    text: str
    points: float
    check: Literal["result", "reasoning"]
    facet: Literal["recall", "explain", "apply", "transfer", "discriminate"]


class GapItemOut(Output):
    form: GapForm
    stem: str
    choices: list[ChoiceOut]
    mcq_key: str | None
    option_explanations: list[str]
    numeric_answer: str | None
    reference: str
    criteria: list[GapCriterionOut]
    points: float
    est_minutes: int
    difficulty_hint: Literal["easy", "medium", "hard"]
    excerpt_ids: list[str]


class GapItemsOut(Output):
    items: list[GapItemOut]


def check_gap_item(item: dict, excerpt_ids: set[str]) -> list[str]:
    problems: list[str] = []
    if not item["stem"].strip():
        problems.append("empty stem")
    if not item["reference"].strip():
        problems.append("empty reference")
    if not item["excerpt_ids"] or not set(item["excerpt_ids"]) <= excerpt_ids:
        problems.append("anchors must cite provided excerpts")
    criteria = item["criteria"]
    if not criteria or any(not c["text"].strip() or c["points"] < 0 for c in criteria):
        problems.append("criteria need text and non-negative points")
    elif item["points"] <= 0 or abs(sum(c["points"] for c in criteria) - item["points"]) > 0.01:
        problems.append("criterion points must sum to the item points")
    choice_ids = [c["id"] for c in item["choices"]]
    if item["form"] == "mcq":
        if len(choice_ids) < 2 or len(set(choice_ids)) != len(choice_ids):
            problems.append("mcq needs two or more distinct choices")
        if item["mcq_key"] is None or choice_ids.count(item["mcq_key"]) != 1:
            problems.append("mcq needs exactly one key among its choices")
        if item["option_explanations"] and len(item["option_explanations"]) != len(choice_ids):
            problems.append("option explanations must match the choices")
    elif choice_ids or item["mcq_key"] is not None:
        problems.append("only mcq items carry choices or a key")
    if item["form"] == "numeric" and parse_number(item["numeric_answer"]) is None:
        problems.append("numeric answer does not parse")
    if item["est_minutes"] < 1:
        problems.append("estimated minutes must be positive")
    try:
        check_texts(item)
    except ValueError:
        problems.append(GARBLED)  # repaired once like any finding, hidden if still garbled
    return problems


TARGET_ITEMS = 4  # a first problem, a one-sleep check, a delayed check, a spare after a miss
TARGET_APPLIED = 2  # delayed mastery needs an applied pass; exams ask for applied work


# Every concept short of items gets the same generated set, so new authentic items retire
# generated ones instead of regenerating them (`top_up`).
GAP_SLOTS = ["recall_or_explain"] * (TARGET_ITEMS - TARGET_APPLIED) + ["applied"] * TARGET_APPLIED


def needed_forms(have: int, applied: int) -> list[str]:
    """Slots to fill, easier first: up to TARGET_ITEMS per concept, TARGET_APPLIED applied."""
    applied_slots = max(0, TARGET_APPLIED - applied)
    recall_slots = max(0, TARGET_ITEMS - have - applied_slots)
    return ["recall_or_explain"] * recall_slots + ["applied"] * applied_slots


def top_up(visible: list, needed: list[str]) -> list:
    """The generated `[slot, item]` pairs that fill `needed`, first matching GAP_SLOTS slot each
    (a hidden item leaves its slot empty)."""
    kept, used = [], set()
    for kind in needed:
        for slot, item in visible:
            if slot not in used and GAP_SLOTS[slot] == kind:
                kept.append([slot, item])
                used.add(slot)
                break
    return sorted(kept, key=lambda pair: pair[0])
