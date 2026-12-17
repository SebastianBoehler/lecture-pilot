"""Derived, observed-only views over a LearnerState (spec §3): no readiness band, no forecasts.

Confidence is ordinal (1-4), so calibration is reported as counts, never as probabilities.
Help counts measure usage; they cannot establish cognitive offloading by themselves.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from lecturepilot.study.evidence import after_sleep

from lecturepilot.study.knowledge import KnowledgeSnapshot
from lecturepilot.study.learner_state import EvidenceState, LearnerState
from lecturepilot.study.records import StrictRecord
from lecturepilot.study.workflow import in_set

OFFLOADING_LEVELS = frozenset({"solution", "worked_step", "sibling_worked_example"})
INDEPENDENT_STATES = frozenset({"independent_once", "demonstrated_after_delay"})
ANY_PASS_STATES = frozenset({"supported", *INDEPENDENT_STATES})


class DelayedPerformance(StrictRecord):
    checked: int
    passed: int
    answer_seconds: int


def delayed_performance(state: LearnerState) -> DelayedPerformance:
    """Timed, verified fresh checks after a prior observation, once per answer.
    Sets have a shared timer, so summing their per-item elapsed times would overcount.
    """
    tz = ZoneInfo(state.timezone)
    delayed = set()
    for track in state.concepts.values():
        prev = None
        for obs in track.history:
            if prev and after_sleep(prev.ts, obs.ts, tz, prev.day, obs.day):
                delayed.add(obs.attempt_id)
            prev = obs
    checks = [
        a
        for a in state.attempts
        if a.attempt_id in delayed
        and a.fresh
        and not a.assisted
        and a.verified
        and a.elapsed_s
        and not in_set(a)
    ]
    return DelayedPerformance(
        checked=len(checks),
        passed=sum(a.full_credit for a in checks),
        answer_seconds=sum(a.elapsed_s for a in checks),
    )


class CalibrationRow(StrictRecord):
    confidence: int
    rated: int
    verified: int
    full_credit: int
    unverified: int
    summary: str


class OffloadingCounts(StrictRecord):
    attempts_committed: int
    unaided_attempts: int
    assisted_attempts: int
    solution_or_worked_step_before_attempt: int
    before_commit_by_level: dict[str, int]
    after_commit_by_level: dict[str, int]


class ErrorLogEntry(StrictRecord):
    attempt_id: str
    item_id: str
    item_revision: int
    concept_ids: list[str]
    ts: datetime
    named_error: str
    error_severity: str | None
    correction_hint: str | None
    verified: bool
    corrected: bool | None


class ConceptCoverage(StrictRecord):
    concept_id: str
    title: str
    exam_weight: float
    weight_share: float
    weight_basis: str
    state: EvidenceState
    item_count: int
    attempts: int


class Coverage(StrictRecord):
    total_weight: float
    weight_with_any_pass: float
    weight_with_independent_pass: float
    weight_demonstrated: float
    weight_untested: float
    concepts: list[ConceptCoverage]
    untested_concepts: list[ConceptCoverage]
    unknown_weight_concepts: list[str]


class StudyViews(StrictRecord):
    calibration: list[CalibrationRow]
    offloading: OffloadingCounts
    error_log: list[ErrorLogEntry]
    coverage: Coverage


def derive_views(state: LearnerState, knowledge: KnowledgeSnapshot) -> StudyViews:
    return StudyViews(
        calibration=calibration(state),
        offloading=offloading(state),
        error_log=error_log(state),
        coverage=coverage(state, knowledge),
    )


def calibration(state: LearnerState) -> list[CalibrationRow]:
    rows = []
    for level in (1, 2, 3, 4):
        rated = [a for a in state.committed() if a.confidence == level]
        verified = [a for a in rated if a.verified]
        full = sum(a.full_credit for a in verified)
        rows.append(
            CalibrationRow(
                confidence=level,
                rated=len(rated),
                verified=len(verified),
                full_credit=full,
                unverified=len(rated) - len(verified),
                summary=(
                    f"{full} of {len(verified)} verified answers at confidence {level} "
                    "earned full credit"
                ),
            )
        )
    return rows


def offloading(state: LearnerState) -> OffloadingCounts:
    committed = state.committed()
    assisted = [a for a in committed if a.assisted]
    before = Counter(level for a in committed for level in a.help_before_commit)
    after = Counter(h.level for h in state.help if not h.before_commit)
    return OffloadingCounts(
        attempts_committed=len(committed),
        unaided_attempts=len(committed) - len(assisted),
        assisted_attempts=len(assisted),
        solution_or_worked_step_before_attempt=sum(
            any(level in OFFLOADING_LEVELS for level in a.help_before_commit) for a in committed
        ),
        before_commit_by_level=dict(sorted(before.items())),
        after_commit_by_level=dict(sorted(after.items())),
    )


def error_log(state: LearnerState) -> list[ErrorLogEntry]:
    entries = [
        ErrorLogEntry(
            attempt_id=a.attempt_id,
            item_id=a.item_id,
            item_revision=a.item_revision,
            concept_ids=list(a.concept_ids),
            ts=a.committed_at,
            named_error=a.named_error,
            error_severity=a.error_severity,
            correction_hint=a.correction_hint,
            verified=a.verified,
            corrected=a.correction_success if a.correction_submitted else None,
        )
        for a in state.committed()
        if a.named_error and a.committed_at is not None
    ]
    return sorted(entries, key=lambda e: (e.ts, e.attempt_id), reverse=True)


def coverage(state: LearnerState, knowledge: KnowledgeSnapshot) -> Coverage:
    total = sum(c.exam_weight for c in knowledge.concepts)
    item_counts = Counter(cid for i in knowledge.items for cid in i.concept_ids)
    attempt_counts = Counter(cid for a in state.committed() for cid in a.concept_ids)
    rows = []
    for concept in sorted(knowledge.concepts, key=lambda c: (-c.exam_weight, c.id)):
        track = state.concepts.get(concept.id)
        rows.append(
            ConceptCoverage(
                concept_id=concept.id,
                title=concept.title,
                exam_weight=concept.exam_weight,
                weight_share=concept.exam_weight / total if total else 0.0,
                weight_basis=concept.weight_basis,
                state=track.state if track else "untested",
                item_count=item_counts[concept.id],
                attempts=attempt_counts[concept.id],
            )
        )

    def weight(states: frozenset[str]) -> float:
        return sum(r.exam_weight for r in rows if r.state in states)

    return Coverage(
        total_weight=total,
        weight_with_any_pass=weight(ANY_PASS_STATES),
        weight_with_independent_pass=weight(INDEPENDENT_STATES),
        weight_demonstrated=weight(frozenset({"demonstrated_after_delay"})),
        weight_untested=weight(frozenset({"untested"})),
        concepts=rows,
        untested_concepts=[r for r in rows if r.state == "untested"],
        unknown_weight_concepts=[r.concept_id for r in rows if r.weight_basis == "unknown"],
    )
