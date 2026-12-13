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
The verdict timeline records when each outcome became known, for prefix-honest diagnostics.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from lecturepilot.study.attempt_fold import AttemptDraft
from lecturepilot.study.events import Graded, GradeDisputed, GradeResolved, SelfMarked
from lecturepilot.study.items import Item


@dataclass(frozen=True)
class Verdict:
    outcome: str  # open | passed | partial | failed | unverified
    criteria_met: frozenset[str] = frozenset()
    source: str | None = None
    reason: str | None = None
    grade: Graded | None = None
    superseded: tuple[Graded, ...] = ()
    timeline: tuple[tuple[int, str], ...] = ()


def _met(grade: Graded) -> frozenset[str]:
    return frozenset(v.id for v in grade.criteria_verdicts if v.met)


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
        sides: set[frozenset[str]] = set()
        if self.machine is not None:
            sides.add(_met(self.machine))
        owner = _met(self.owner) if self.owner else self.self_met
        if owner is not None:
            sides.add(owner)
        if self.resolved is not None:
            sides.add(self.resolved)
        if len(sides) > 1 or (self.voided and sides):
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
            return _score(self.item, self.resolved, "resolution", self.basis, superseded)
        chosen = self.owner or self.machine
        if chosen is None:
            return _unverified("self-marked only" if self.self_met is not None else "ungraded")
        if chosen.uncertain:
            return _unverified("uncertain grade", chosen)
        if not self.valid(chosen):
            return _unverified("grade does not match rubric", chosen)
        # An agreeing machine grade still carries the named error when the owner names none.
        feedback = self.machine if self.machine and not chosen.named_error else chosen
        return _score(self.item, _met(chosen), chosen.grader, feedback, superseded)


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
    )


def _score(
    item: Item,
    met: frozenset[str],
    source: str,
    grade: Graded | None,
    superseded: tuple[Graded, ...] = (),
) -> Verdict:
    rubric = item.private.criterion_ids()
    if not met <= rubric:
        return _unverified("grade does not match rubric", grade)
    if met == rubric:
        outcome = "passed"
    elif met:
        outcome = "partial"
    else:
        outcome = "failed"
    return Verdict(
        outcome=outcome, criteria_met=met, source=source, grade=grade, superseded=superseded
    )
