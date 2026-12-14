"""Credit only what was tested: map one attempt's criterion outcomes onto concepts and facets.

Each criterion credits its mapped concept (else every concept of the item) under its facet.
A group of criteria (one concept, or one concept and facet) passes when all its required
criteria are met, fails when any required criterion is unmet, and yields no observation while
a required criterion is unclear. A required criterion the task never asked for (not elicited)
drops out; a group left with no asked required criterion yields no observation. A group of
only optional criteria can pass but never fail. Attempts issued before rubrics were bound (`grader_policy` missing) replay
with facet `unknown`: their demand was never recorded, so no facet is inferred from a tag.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from lecturepilot.study.items import APPLIED_FACETS, Item, RubricCriterion
from lecturepilot.study.learner_state import AttemptRecord

UNKNOWN = "unknown"


@dataclass
class Credit:
    concepts: dict[str, bool] = field(default_factory=dict)
    facets: dict[tuple[str, str], bool] = field(default_factory=dict)
    criteria: dict[str, bool] = field(default_factory=dict)  # decided criteria only
    applied: dict[str, bool] = field(default_factory=dict)  # per concept: applied evidence


def outcomes_of(record: AttemptRecord, item: Item) -> dict[str, str]:
    """Per-criterion outcomes; a verified verdict without them (could not start) is all-or-
    nothing over the rubric it answered."""
    if record.criterion_outcomes:
        return dict(record.criterion_outcomes)
    if not record.verified:
        return {}
    met = set(record.criteria_met)
    return {c.id: "met" if c.id in met else "unmet" for c in item.private.criteria}


def attempt_credit(record: AttemptRecord, item: Item | None, legacy: bool) -> Credit:
    credit = Credit()
    if item is None:
        return credit
    outcomes = outcomes_of(record, item)
    if not outcomes:
        return credit
    by_concept: dict[str, list[tuple[RubricCriterion, str]]] = {}
    by_facet: dict[tuple[str, str], list[tuple[RubricCriterion, str]]] = {}
    for criterion in item.private.criteria:
        outcome = outcomes.get(criterion.id, "unclear")
        if outcome in ("met", "unmet"):
            credit.criteria[criterion.id] = outcome == "met"
        facet = criterion.facet if criterion.facet and not legacy else UNKNOWN
        for concept_id in item.criterion_concepts(criterion):
            by_concept.setdefault(concept_id, []).append((criterion, outcome))
            by_facet.setdefault((concept_id, facet), []).append((criterion, outcome))
    credit.concepts = _decide(by_concept)
    credit.facets = _decide(by_facet)
    faceted = not legacy and bool(item.facets)
    for concept_id, group in by_concept.items():
        credit.applied[concept_id] = (
            any(c.facet in APPLIED_FACETS and o == "met" for c, o in group)
            if faceted
            else item.applied
        )
    return credit


def applied_concepts(item: Item) -> set[str]:
    """Concepts this item can show applied evidence for: those an apply or transfer criterion
    maps to (every concept of a legacy applied task)."""
    if not item.facets:
        return set(item.concept_ids) if item.applied else set()
    return {
        concept_id
        for c in item.private.criteria
        if c.facet in APPLIED_FACETS
        for concept_id in item.criterion_concepts(c)
    }


def _decide(groups: dict) -> dict:
    decided = {}
    for key, group in groups.items():
        required = [outcome for criterion, outcome in group if criterion.required]
        asked = [outcome for outcome in required if outcome != "not_elicited"]
        if asked:
            if "unmet" in asked:
                decided[key] = False
            elif all(o == "met" for o in asked):
                decided[key] = True
        elif not required and any(outcome == "met" for _, outcome in group):
            decided[key] = True
    return decided


def facet_applied(facet: str, item: Item) -> bool:
    """A known facet's demand is its own; legacy evidence keeps the item's task spec."""
    return facet in APPLIED_FACETS if facet != UNKNOWN else item.applied


def conditions(record: AttemptRecord) -> list[str]:
    found = {f"mode:{record.mode}"} if record.mode else set()
    if record.paper:
        found.add("paper")
    found |= {f"help:{level}" for level in record.help_before_commit}
    return sorted(found)
