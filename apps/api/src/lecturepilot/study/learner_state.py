"""LearnerState: the deterministic result of replaying a course's event log."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from lecturepilot.study.events import HelpLevel, IssueMode, IssueVariant
from lecturepilot.study.records import StrictRecord

EvidenceState = Literal[
    "untested",
    "needs_work",
    "supported",
    "independent_once",
    "demonstrated_after_delay",
    "relearning",
]
AttemptOutcome = Literal["open", "passed", "partial", "failed", "unverified"]

# Planner input only (`1 - evidence`); never shown as a mastery probability.
EVIDENCE_VALUE: dict[str, float] = {
    "untested": 0.0,
    "needs_work": 0.2,
    "relearning": 0.35,
    "supported": 0.4,
    "independent_once": 0.7,
    "demonstrated_after_delay": 1.0,
}
PASSED_STATES = frozenset({"supported", "independent_once", "demonstrated_after_delay"})
WEAK_STATES = frozenset({"needs_work", "relearning"})  # the last verified evidence failed


class EvidenceObservation(StrictRecord):
    """One verified outcome that touched a concept or criterion track."""

    attempt_id: str
    ts: datetime
    day: date | None = None  # recorded study day of the commit (legacy: from the zone)
    seq: int = 0  # replay order (timestamp, then log order); breaks timestamp ties
    item_id: str
    item_revision: int
    passed: bool
    assisted: bool
    fresh: bool
    applied: bool
    # Conditions of the observation (issue mode, paper, help levels before commit), kept so a
    # goal standard can filter them later; they never change the state machine.
    conditions: list[str] = Field(default_factory=list)


class StateTransition(StrictRecord):
    ts: datetime
    attempt_id: str
    state: EvidenceState


class EvidenceTrack(StrictRecord):
    key: str
    state: EvidenceState = "untested"
    history: list[EvidenceObservation] = Field(default_factory=list)
    transitions: list[StateTransition] = Field(default_factory=list)
    failures_since_pass: int = 0
    last_pass_at: datetime | None = None
    last_failure_at: datetime | None = None
    learned_at: datetime | None = None  # learning moment of the current epoch
    delayed_passes: int = 0  # mastery steps done in this epoch: 0, 1 or 2 (= demonstrated)
    step_at: datetime | None = None  # last mastery step (else the learning moment)

    @property
    def ever_passed(self) -> bool:
        return self.last_pass_at is not None


class HelpRecord(StrictRecord):
    ts: datetime
    level: HelpLevel
    before_commit: bool
    attempt_id: str | None
    item_id: str | None


class VerdictChange(StrictRecord):
    """When (replay position) an attempt's outcome became what it is from then on."""

    seq: int
    outcome: AttemptOutcome


class AttemptRecord(StrictRecord):
    attempt_id: str
    item_id: str
    item_revision: int
    family_id: str | None
    concept_ids: list[str]
    mode: IssueMode | None
    variant: IssueVariant = "standard"
    mock_id: str | None = None  # set membership, from the issue event
    grader_policy: str | None = None  # bound at issue; None = legacy (facets unknown)
    worksheet_id: str | None = None
    entry_mode: IssueMode | None = None  # a set item's plan entry mode (see ItemIssued)
    paper: bool = False
    issued_at: datetime | None
    committed_at: datetime | None
    commit_seq: int | None = None
    committed_day: date | None = None  # recorded study day (legacy: None)
    could_not_start: bool = False
    answer_sha256: str | None = None  # digest of the committed answer file
    elapsed_s: int | None = None
    help_before_commit: list[HelpLevel] = Field(default_factory=list)
    assisted: bool = False
    fresh: bool = False
    applied: bool = False
    confidence: int | None = None
    revealed: bool = False
    self_marked: list[str] | None = None
    self_mark_skipped: bool = False
    keyed: bool = False  # a certain answer-key grade covers the rubric: no self-mark step
    outcome: AttemptOutcome = "open"
    unverified_reason: str | None = None
    verdict_source: str | None = None
    criteria_met: list[str] = Field(default_factory=list)
    criterion_outcomes: dict[str, str] = Field(default_factory=dict)  # id -> met|unmet|...
    named_error: str | None = None
    error_severity: str | None = None
    correction_hint: str | None = None
    superseded_errors: list[str] = Field(default_factory=list)  # audit only, not verified
    verdict_timeline: list[VerdictChange] = Field(default_factory=list)
    correction_submitted: bool = False
    correction_success: bool | None = None

    @property
    def verified(self) -> bool:
        return self.outcome in {"passed", "partial", "failed"}

    @property
    def full_credit(self) -> bool:
        return self.outcome == "passed"

    @property
    def plan_mode(self) -> str | None:
        """What the attempt was for in the plan: a worksheet item answers as its entry did."""
        return self.entry_mode or self.mode

    @property
    def tested_out(self) -> bool:
        """A fresh, unaided, verified full-credit answer: the topic needs no teaching."""
        return self.full_credit and self.fresh and not self.assisted


class LearnerState(StrictRecord):
    course_id: str
    as_of: datetime
    knowledge_revision: str
    attempts: list[AttemptRecord]
    concepts: dict[str, EvidenceTrack]
    # concept id -> facet (recall|explain|apply|transfer|discriminate|unknown) -> track;
    # `unknown` holds legacy evidence whose rubric had no facets.
    facets: dict[str, dict[str, EvidenceTrack]] = Field(default_factory=dict)
    criteria: dict[str, dict[str, EvidenceTrack]]  # family id -> criterion id -> track
    help: list[HelpRecord]
    exposed_items: dict[str, datetime]
    flagged_items: list[tuple[str, int]]
    placement_skipped: bool = False
    course_minutes_override: int | None = None
    deprioritised: list[str] = Field(default_factory=list)  # concepts set aside by the owner
    # The learner's call on how likely a concept is examined (absent: normal).
    relevance: dict[str, Literal["core", "unlikely", "skip"]] = Field(default_factory=dict)
    timezone: str = "UTC"  # local study days for the mastery rule
    first_activity: datetime | None = None
    warnings: list[str] = Field(default_factory=list)

    def attempt(self, attempt_id: str) -> AttemptRecord:
        for record in self.attempts:
            if record.attempt_id == attempt_id:
                return record
        raise KeyError(attempt_id)

    def open_attempts(self) -> list[AttemptRecord]:
        return [a for a in self.attempts if a.outcome == "open"]

    def committed(self) -> list[AttemptRecord]:
        return [a for a in self.attempts if a.committed_at is not None]

    def evidence_value(self, concept_id: str) -> float:
        track = self.concepts.get(concept_id)
        return EVIDENCE_VALUE[track.state if track else "untested"]

    def weak_facets(self, concept_ids) -> set[str]:
        """Facets (recall, explain, apply, ...) whose verified evidence on these concepts is a
        failure (`needs_work`, `relearning`). Legacy evidence without facets says nothing."""
        return {
            facet
            for c in concept_ids
            for facet, track in self.facets.get(c, {}).items()
            if facet != "unknown" and track.state in WEAK_STATES
        }

    def is_flagged(self, item_id: str, revision: int) -> bool:
        return (item_id, revision) in self.flagged_items
