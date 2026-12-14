"""Effective verdict of one committed attempt, folded over its grading events in log order.

- A grade counts only if it is certain and covers exactly the item's rubric (a deterministic
  grade cannot grade an MCQ issued without its choices). The latest machine grade
  (deterministic or model) supersedes earlier machine grades; an owner grade outranks it.
- Disagreement between the machine grade, the owner side (owner grade, else the learner's
  self-mark) and any earlier resolution is a dispute. A dispute is sticky: only an explicit
  `grade_resolved` clears it, never a later matching self-mark.
- A resolution needs something to adjudicate (an open dispute, an uncertain or an invalid
  grade); orphan resolutions are ignored. `upheld` needs a valid machine grade, `overturned`
  a verdict within the rubric. A later grade or self-mark that disagrees with the resolved
  verdict (or follows a void) opens a new dispute.
- Feedback from superseded or overturned grades is kept apart from the current named error.
- The owner is the learner: an owner-only verdict (an `overturned` resolution, or an owner
  grade without a machine grade) that credits any criterion stays unverified ("owner
  judgement only"): it schedules practice but is never independent evidence. An owner-only
  verdict that credits nothing stays a failure.
- Criterion outcomes are `met | unmet | unclear | not_elicited`. Only decided criteria (met or
  unmet) can disagree with the owner side. A required criterion the task never asked for
  (not elicited) drops out of the decision. A required criterion unmet -> partial or failed;
  every remaining required criterion met (at least one) -> passed; otherwise (one unclear, or
  none asked) the attempt stays unverified ("unclear evidence") while its decided criteria
  keep their outcomes for criterion-level credit.
The verdict timeline records when each outcome became known, for prefix-honest diagnostics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping

from lecturepilot.study.attempt_fold import AttemptDraft
from lecturepilot.study.events import Graded, GradeDisputed, GradeResolved, SelfMarked
from lecturepilot.study.items import Item


GRADER_POLICY = "criteria-v2"  # bound to every new issue (`ItemIssued.grader_policy`)
UNCLEAR = "unclear evidence"
OWNER_ONLY = "owner judgement only"


@dataclass(frozen=True)
class Verdict:
    outcome: str  # open | passed | partial | failed | unverified
    criteria_met: frozenset[str] = frozenset()
    source: str | None = None
    reason: str | None = None
    grade: Graded | None = None
    superseded: tuple[Graded, ...] = ()
    timeline: tuple[tuple[int, str], ...] = ()
    # Per-criterion outcome of the accepted grade (also when unverified for unclear evidence).
    outcomes: Mapping[str, str] = field(default_factory=dict)


def _met(grade: Graded) -> frozenset[str]:
    return frozenset(v.id for v in grade.criteria_verdicts if v.met)


def _decided(grade: Graded) -> frozenset[str]:
    return frozenset(v.id for v in grade.criteria_verdicts if v.result in ("met", "unmet"))


def _outcomes(grade: Graded) -> dict[str, str]:
    return {v.id: v.result for v in grade.criteria_verdicts}


def _unverified(reason: str, grade: Graded | None = None) -> Verdict:
    return Verdict(outcome="unverified", reason=reason, grade=grade)


@dataclass
class _Walk:
    item: Item
    variant: str
    machine: Graded | None = None
    owner: Graded | None = None
    self_met: frozenset[str] | None = None
    disputed: bool = False
    resolved: frozenset[str] | None = None
    voided: bool = False
    basis: Graded | None = None
    superseded: list[Graded] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def valid(self, grade: Graded) -> bool:
        if grade.grader == "deterministic" and self.variant == "without_choices":
            return False
        return {v.id for v in grade.criteria_verdicts} == self.item.private.criterion_ids()

    def needs_adjudication(self) -> bool:
        chosen = self.owner or self.machine
        return self.disputed or bool(chosen and (chosen.uncertain or not self.valid(chosen)))

    def _disagreement(self) -> None:
        """Sides are (met ids, decided ids); they disagree on a criterion both decided."""
        rubric = self.item.private.criterion_ids()
        sides: list[tuple[frozenset[str], frozenset[str]]] = []
        if self.machine is not None:
            sides.append((_met(self.machine), _decided(self.machine)))
        if self.owner is not None:
            sides.append((_met(self.owner), _decided(self.owner)))
        elif self.self_met is not None:
            sides.append((self.self_met, rubric))
        if self.resolved is not None:
            sides.append((self.resolved, rubric))
        for i, (met_a, scope_a) in enumerate(sides):
            for met_b, scope_b in sides[i + 1 :]:
                scope = scope_a & scope_b
                if met_a & scope != met_b & scope:
                    self.disputed = True
        if self.voided and sides:
            self.disputed = True

    def apply(self, event: object) -> None:
        if isinstance(event, Graded):
            slot = "owner" if event.grader == "owner" else "machine"
            if (previous := getattr(self, slot)) is not None:
                self.superseded.append(previous)
            setattr(self, slot, event)
            self._disagreement()
        elif isinstance(event, SelfMarked):
            self.self_met = frozenset(event.criteria_met)
            self._disagreement()
        elif isinstance(event, GradeDisputed):
            graded = self.machine or self.owner or self.resolved is not None or self.voided
            if graded or self.self_met is not None:
                self.disputed = True
            else:
                self.warnings.append(f"dispute {event.event_id} ignored: nothing graded yet")
        elif isinstance(event, GradeResolved):
            self._resolve(event)

    def _resolve(self, event: GradeResolved) -> None:
        if not self.needs_adjudication():
            self.warnings.append(f"resolution {event.event_id} ignored: nothing to adjudicate")
            return
        rubric = self.item.private.criterion_ids()
        if event.resolution == "upheld":
            if self.machine is None or not self.valid(self.machine):
                self.warnings.append(f"resolution {event.event_id} ignored: no valid grade")
                return
            resolved, basis, voided = _met(self.machine), self.machine, False
        elif event.resolution == "overturned":
            resolved = frozenset(event.criteria_met or [])
            if not resolved <= rubric:
                self.warnings.append(f"resolution {event.event_id} ignored: outside the rubric")
                return
            resolved, basis, voided = resolved, None, False
        else:
            resolved, basis, voided = None, None, True
        for grade in (self.machine, self.owner):
            if grade is not None and grade is not basis:
                self.superseded.append(grade)
        self.machine = self.owner = self.self_met = None
        self.resolved, self.basis, self.voided, self.disputed = resolved, basis, voided, False

    def verdict(self) -> Verdict:
        superseded = tuple(self.superseded)
        if self.disputed:
            return _unverified("disputed", self.machine or self.owner)
        if self.voided:
            return Verdict(outcome="unverified", reason="voided", superseded=superseded)
        if self.resolved is not None:
            if self.basis is None:
                outcomes = _from_met(self.item, self.resolved)
                return _owner_only(_score(self.item, outcomes, "resolution", None, superseded))
            return _score(self.item, _outcomes(self.basis), "resolution", self.basis, superseded)
        chosen = self.owner or self.machine
        if chosen is None:
            return _unverified("self-marked only" if self.self_met is not None else "ungraded")
        if chosen.uncertain:
            return _unverified("uncertain grade", chosen)
        if not self.valid(chosen):
            return _unverified("grade does not match rubric", chosen)
        # An agreeing machine grade still carries the named error when the owner names none.
        feedback = self.machine if self.machine and not chosen.named_error else chosen
        scored = _score(self.item, _outcomes(chosen), chosen.grader, feedback, superseded)
        return _owner_only(scored) if self.machine is None else scored


def answer_keyed(draft: AttemptDraft, item: Item | None) -> bool:
    """A certain deterministic grade covers the whole rubric: the key settled the attempt."""
    if item is None:
        return False
    walk = _Walk(item=item, variant=draft.variant)
    return any(
        isinstance(e, Graded) and e.grader == "deterministic" and not e.uncertain and walk.valid(e)
        for _, e in draft.marks
    )


def _owner_only(verdict: Verdict) -> Verdict:
    """The learner's own judgement never credits a criterion as independent evidence."""
    if not verdict.criteria_met:
        return verdict
    return Verdict(
        outcome="unverified",
        criteria_met=verdict.criteria_met,
        source=verdict.source,
        reason=OWNER_ONLY,
        grade=verdict.grade,
        superseded=verdict.superseded,
    )


def effective_verdict(
    draft: AttemptDraft, item: Item | None, flag_seq: int | None, warnings: list[str]
) -> Verdict:
    assert draft.commit is not None and draft.commit_seq is not None
    static = _static_verdict(draft, item, flag_seq)
    if static is not None:
        return _with_timeline(static, ((draft.commit_seq, static.outcome),))
    assert item is not None
    walk = _Walk(item=item, variant=draft.variant)
    current = walk.verdict()
    timeline = [(draft.commit_seq, current.outcome)]
    for seq, event in draft.marks:
        if flag_seq is not None and seq > flag_seq:
            break
        walk.apply(event)
        current = walk.verdict()
        if current.outcome != timeline[-1][1]:
            timeline.append((seq, current.outcome))
    warnings.extend(f"attempt {draft.attempt_id}: {w}" for w in walk.warnings)
    if flag_seq is not None:
        current = _unverified("item flagged", current.grade)
        if timeline[-1][1] != "unverified":
            timeline.append((flag_seq, "unverified"))
    return _with_timeline(current, tuple(timeline))


def _static_verdict(draft: AttemptDraft, item: Item | None, flag_seq: int | None) -> Verdict | None:
    if item is None:
        return _unverified("unknown item revision")
    if draft.binding_error:
        return _unverified(draft.binding_error)
    if draft.criteria_digest and draft.criteria_digest != item.private.criteria_digest():
        return _unverified("rubric changed since issue")
    if item.status == "sealed" and draft.mode != "sealed_mock":
        return _unverified("sealed item outside the sealed mock")
    if item.status in ("flagged", "quarantined") or (
        flag_seq is not None and flag_seq < (draft.commit_seq or 0)
    ):
        return _unverified("item flagged")
    if draft.commit is not None and draft.commit.could_not_start:
        return Verdict(outcome="failed", source="could_not_start")
    return None


def _with_timeline(verdict: Verdict, timeline: tuple[tuple[int, str], ...]) -> Verdict:
    return Verdict(
        outcome=verdict.outcome,
        criteria_met=verdict.criteria_met,
        source=verdict.source,
        reason=verdict.reason,
        grade=verdict.grade,
        superseded=verdict.superseded,
        timeline=timeline,
        outcomes=verdict.outcomes,
    )


def _from_met(item: Item, met: frozenset[str]) -> dict[str, str]:
    return {c.id: "met" if c.id in met else "unmet" for c in item.private.criteria}


def _score(
    item: Item,
    outcomes: dict[str, str],
    source: str,
    grade: Graded | None,
    superseded: tuple[Graded, ...] = (),
) -> Verdict:
    if set(outcomes) != item.private.criterion_ids():
        return _unverified("grade does not match rubric", grade)
    met = frozenset(i for i, o in outcomes.items() if o == "met")
    required = item.private.required_ids()
    unmet = {i for i in required if outcomes[i] == "unmet"}
    asked = {i for i in required if outcomes[i] != "not_elicited"}
    reason = None
    if unmet:
        outcome = "partial" if met & required else "failed"
    elif asked and met >= asked:
        outcome = "passed"
    else:
        outcome, reason = "unverified", UNCLEAR
    return Verdict(
        outcome=outcome,
        criteria_met=met,
        source=source,
        reason=reason,
        grade=grade,
        superseded=superseded,
        outcomes=MappingProxyType(dict(outcomes)),
    )
