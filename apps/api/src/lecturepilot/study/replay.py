"""Pure learner model: `replay(events, knowledge, now) -> LearnerState` (spec §3).

Events after `now` are ignored, so replay can be evaluated "as of" any instant. Events are
ordered by timestamp; ties keep log order. Evidence binds to the item revision that was
attempted; distinctness and freshness bind to the item id.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone

from lecturepilot.study.attempt_fold import AttemptDraft, Fold, fold_events
from lecturepilot.study.events import StudyEvent
from lecturepilot.study.evidence import evaluate_track
from lecturepilot.study.grading import Verdict, effective_verdict
from lecturepilot.study.items import Item
from lecturepilot.study.knowledge import KnowledgeSnapshot
from lecturepilot.study.learner_state import AttemptRecord, EvidenceObservation, LearnerState

EXAM_STYLE_MODES = frozenset({"mixed", "mock", "sealed_mock"})


def replay(
    events: Iterable[StudyEvent], knowledge: KnowledgeSnapshot, now: datetime
) -> LearnerState:
    if now.tzinfo is None:
        raise ValueError("replay needs a timezone-aware `now`")
    now = now.astimezone(timezone.utc)
    ordered = _ordered(events, knowledge.course_id, now)
    fold = fold_events(ordered)
    attempts = _attempt_records(fold, knowledge)
    concept_obs: dict[str, list[EvidenceObservation]] = {c.id: [] for c in knowledge.concepts}
    criterion_obs: dict[str, list[EvidenceObservation]] = {}
    for record, verdict in attempts:
        if not record.verified:
            continue
        for concept_id in record.concept_ids:
            concept_obs.setdefault(concept_id, []).append(_observe(record, record.full_credit))
        rubric = knowledge.item_revision(record.item_id, record.item_revision)
        for criterion in rubric.private.criteria if rubric else []:
            key = f"{record.family_id}/{criterion.id}"
            met = criterion.id in verdict.criteria_met
            criterion_obs.setdefault(key, []).append(_observe(record, met))
    return LearnerState(
        course_id=knowledge.course_id,
        as_of=now,
        knowledge_revision=knowledge.revision,
        attempts=[record for record, _ in attempts],
        concepts={key: evaluate_track(key, obs) for key, obs in sorted(concept_obs.items())},
        criteria={key: evaluate_track(key, obs) for key, obs in sorted(criterion_obs.items())},
        help=fold.help,
        exposed_items=dict(sorted(fold.exposed.items())),
        flagged_items=fold.flagged,
        placement_skipped=fold.placement_skipped,
        course_minutes_override=fold.course_minutes,
        first_activity=ordered[0].ts if ordered else None,
        warnings=fold.warnings + _binding_warnings(fold, knowledge),
    )


def _ordered(events: Iterable[StudyEvent], course_id: str, now: datetime) -> list[StudyEvent]:
    kept: list[tuple[datetime, int, StudyEvent]] = []
    for index, event in enumerate(events):
        if event.course_id != course_id:
            raise ValueError(f"event {event.event_id} belongs to course {event.course_id}")
        if event.ts <= now:
            kept.append((event.ts, index, event))
    kept.sort(key=lambda entry: (entry[0], entry[1]))
    return [event for _, _, event in kept]


def _attempt_records(
    fold: Fold, knowledge: KnowledgeSnapshot
) -> list[tuple[AttemptRecord, Verdict]]:
    drafts = sorted(
        fold.drafts.values(),
        key=lambda d: (_sort_ts(d), d.attempt_id),
    )
    seen_items: set[str] = set()
    out: list[tuple[AttemptRecord, Verdict]] = []
    for draft in drafts:
        item = knowledge.item_revision(draft.item_id, draft.item_revision)
        if draft.commit is None:
            out.append((_record(draft, item, Verdict(outcome="open"), False), Verdict("open")))
            continue
        exposed_at = fold.exposed.get(draft.item_id)
        fresh = draft.item_id not in seen_items and not (
            exposed_at is not None and exposed_at < draft.commit.ts
        )
        seen_items.add(draft.item_id)
        flagged = (draft.item_id, draft.item_revision) in fold.flagged
        verdict = effective_verdict(draft, item, flagged)
        out.append((_record(draft, item, verdict, fresh), verdict))
    return out


def _sort_ts(draft: AttemptDraft) -> datetime:
    if draft.commit is not None:
        return draft.commit.ts
    assert draft.issued_at is not None
    return draft.issued_at


def _record(draft: AttemptDraft, item: Item | None, verdict: Verdict, fresh: bool) -> AttemptRecord:
    commit = draft.commit
    grade = verdict.grade
    applied = bool(item and item.applied) or draft.mode in EXAM_STYLE_MODES
    return AttemptRecord(
        attempt_id=draft.attempt_id,
        item_id=draft.item_id,
        item_revision=draft.item_revision,
        family_id=item.family_id if item else None,
        concept_ids=list(item.concept_ids) if item else [],
        mode=draft.mode,
        issued_at=draft.issued_at,
        committed_at=commit.ts if commit else None,
        could_not_start=bool(commit and commit.could_not_start),
        elapsed_s=commit.elapsed_s if commit else None,
        help_before_commit=list(draft.help_before),
        assisted=bool(draft.help_before),
        fresh=fresh,
        applied=applied,
        confidence=draft.confidence,
        revealed=draft.revealed,
        self_marked=list(draft.self_mark.criteria_met) if draft.self_mark else None,
        outcome=verdict.outcome,
        unverified_reason=verdict.reason,
        verdict_source=verdict.source,
        criteria_met=sorted(verdict.criteria_met),
        named_error=grade.named_error if grade else None,
        error_severity=grade.error_severity if grade else None,
        correction_hint=grade.correction_hint if grade else None,
        correction_submitted=draft.correction is not None,
        correction_success=draft.correction.success if draft.correction else None,
    )


def _observe(record: AttemptRecord, passed: bool) -> EvidenceObservation:
    assert record.committed_at is not None
    return EvidenceObservation(
        attempt_id=record.attempt_id,
        ts=record.committed_at,
        item_id=record.item_id,
        item_revision=record.item_revision,
        passed=passed,
        assisted=record.assisted,
        fresh=record.fresh,
        applied=record.applied,
    )


def _binding_warnings(fold: Fold, knowledge: KnowledgeSnapshot) -> list[str]:
    missing = sorted(
        {
            f"{d.item_id}@{d.item_revision}"
            for d in fold.drafts.values()
            if knowledge.item_revision(d.item_id, d.item_revision) is None
        }
    )
    return [f"attempts reference unknown item revision {key}" for key in missing]
