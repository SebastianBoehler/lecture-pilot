"""Effective verdict of one committed attempt: which grade counts, and whether it is verified.

A pass needs a grade that is neither uncertain nor disputed. Machine (deterministic/model)
versus owner disagreement, including the learner's own criterion ticks, is a dispute until an
explicit `grade_resolved` event adjudicates it.
"""

from __future__ import annotations

from dataclasses import dataclass

from lecturepilot.study.attempt_fold import AttemptDraft
from lecturepilot.study.events import Graded
from lecturepilot.study.items import Item


@dataclass(frozen=True)
class Verdict:
    outcome: str  # passed | partial | failed | unverified
    criteria_met: frozenset[str] = frozenset()
    source: str | None = None
    reason: str | None = None
    grade: Graded | None = None


def _met(grade: Graded) -> frozenset[str]:
    return frozenset(v.id for v in grade.criteria_verdicts if v.met)


def _latest(grades: list[Graded], *graders: str) -> Graded | None:
    matching = [g for g in grades if g.grader in graders]
    return matching[-1] if matching else None


def _unverified(reason: str, grade: Graded | None = None) -> Verdict:
    return Verdict(outcome="unverified", reason=reason, grade=grade)


def effective_verdict(draft: AttemptDraft, item: Item | None, flagged: bool) -> Verdict:
    if item is None:
        return _unverified("unknown item revision")
    if flagged or item.status in ("flagged", "quarantined"):
        return _unverified("item flagged")
    if draft.commit is not None and draft.commit.could_not_start:
        return Verdict(outcome="failed", source="could_not_start")
    resolution = draft.resolutions[-1] if draft.resolutions else None
    resolved_at = resolution.ts if resolution else None

    def after_resolution(ts) -> bool:
        return resolved_at is None or ts > resolved_at

    machine = _latest(draft.grades, "deterministic") or _latest(draft.grades, "model")
    owner = _latest(draft.grades, "owner")
    owner_met = _met(owner) if owner else None
    owner_ts = owner.ts if owner else None
    if owner is None and draft.self_mark is not None:
        owner_met, owner_ts = frozenset(draft.self_mark.criteria_met), draft.self_mark.ts
    if any(after_resolution(d.ts) for d in draft.disputes):
        return _unverified("disputed", machine)
    if machine and owner_met is not None and _met(machine) != owner_met:
        if after_resolution(machine.ts) or after_resolution(owner_ts):
            return _unverified("disputed", machine)

    newer_grades = [g for g in draft.grades if after_resolution(g.ts)]
    if resolution is not None and not newer_grades:
        if resolution.resolution == "voided":
            return _unverified("voided")
        if resolution.resolution == "overturned":
            return _score(item, frozenset(resolution.criteria_met or []), "resolution", machine)
        chosen = machine or owner
        if chosen is None:
            return _unverified("ungraded")
        return _score(item, _met(chosen), "resolution", chosen)

    chosen = owner or machine
    if chosen is None:
        return _unverified("self-marked only" if draft.self_mark else "ungraded")
    if chosen.uncertain:
        return _unverified("uncertain grade", chosen)
    if {v.id for v in chosen.criteria_verdicts} != item.private.criterion_ids():
        return _unverified("grade does not match rubric", chosen)
    return _score(item, _met(chosen), chosen.grader, chosen)


def _score(item: Item, met: frozenset[str], source: str, grade: Graded | None) -> Verdict:
    rubric = item.private.criterion_ids()
    if not met <= rubric:
        return _unverified("grade does not match rubric", grade)
    if met == rubric:
        outcome = "passed"
    elif met:
        outcome = "partial"
    else:
        outcome = "failed"
    return Verdict(outcome=outcome, criteria_met=met, source=source, grade=grade)
