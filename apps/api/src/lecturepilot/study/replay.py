"""Pure learner model: `replay(events, knowledge, now, timezone) -> LearnerState` (spec §3).

Events after `now` are ignored, so replay can be evaluated "as of" any instant. Events are
ordered by timestamp; ties keep log order, and that position (`seq`) is carried through
commits, exposures, adjudication and evidence. Evidence binds to the item revision that was
attempted; distinctness and freshness bind to the item id. Criterion outcomes credit their
concepts and facets (`credit.py`), never the whole item; concept, facet and criterion tracks
share one state machine. Criterion tracks are keyed by (family id, criterion id). `timezone`
defines local study days for the one-sleep mastery rule.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from lecturepilot.study.attempt_fold import AttemptDraft, Fold, fold_events
from lecturepilot.study.credit import (
    UNKNOWN,
    applied_concepts,
    attempt_credit,
    conditions,
    facet_applied,
)
from lecturepilot.study.events import StudyEvent
from lecturepilot.study.evidence import evaluate_track
from lecturepilot.study.grading import Verdict, answer_keyed, effective_verdict
from lecturepilot.study.items import Item
from lecturepilot.study.knowledge import KnowledgeSnapshot
from lecturepilot.study.learner_state import (
    AttemptRecord,
    EvidenceObservation,
    EvidenceTrack,
    LearnerState,
    VerdictChange,
)


def replay(
    events: Iterable[StudyEvent],
    knowledge: KnowledgeSnapshot,
    now: datetime,
    timezone_name: str = "UTC",
) -> LearnerState:
    if now.tzinfo is None:
        raise ValueError("replay needs a timezone-aware `now`")
    now = now.astimezone(timezone.utc)
    tz = ZoneInfo(timezone_name)
    ordered = _ordered(events, knowledge.course_id, now)
    fold = fold_events(ordered)
    warnings = list(fold.warnings)
    attempts = _attempt_records(fold, knowledge, warnings)
    concept_obs: dict[str, list[EvidenceObservation]] = {c.id: [] for c in knowledge.concepts}
    facet_obs: dict[tuple[str, str], list[EvidenceObservation]] = {}
    criterion_obs: dict[tuple[str, str], list[EvidenceObservation]] = {}
    for record, _ in attempts:
        if record.committed_at is None:
            continue
        item = knowledge.item_revision(record.item_id, record.item_revision)
        credit = attempt_credit(record, item, legacy=record.grader_policy is None)
        for concept_id, passed in credit.concepts.items():
            obs = _observe(record, passed, credit.applied.get(concept_id, False))
            concept_obs.setdefault(concept_id, []).append(obs)
        for key, passed in credit.facets.items():
            facet_obs.setdefault(key, []).append(
                _observe(record, passed, facet_applied(key[1], item))
            )
        for criterion_id, met in credit.criteria.items():
            key = (record.family_id or "", criterion_id)
            criterion_obs.setdefault(key, []).append(_observe(record, met, item.applied))
    applied = _applied_concepts(knowledge)

    def track(key: str, obs: list[EvidenceObservation], facet: str | None = None):
        needs = (facet in (None, UNKNOWN)) and (key in applied)
        return evaluate_track(key, obs, tz, require_applied=needs)

    facets: dict[str, dict[str, EvidenceTrack]] = {}
    for (concept_id, facet), obs in sorted(facet_obs.items()):
        facets.setdefault(concept_id, {})[facet] = track(concept_id, obs, facet)
    return LearnerState(
        course_id=knowledge.course_id,
        as_of=now,
        knowledge_revision=knowledge.revision,
        attempts=[record for record, _ in attempts],
        concepts={key: track(key, obs) for key, obs in sorted(concept_obs.items())},
        facets=facets,
        criteria=_criterion_tracks(criterion_obs, tz),
        help=fold.help,
        exposed_items={item_id: ts for item_id, (_, ts) in sorted(fold.exposed.items())},
        flagged_items=list(fold.flagged),
        placement_skipped=fold.placement_skipped,
        course_minutes_override=fold.course_minutes,
        deprioritised=sorted(fold.deprioritised),
        relevance=dict(sorted(fold.relevance.items())),
        timezone=timezone_name,
        first_activity=ordered[0].ts if ordered else None,
        warnings=warnings + _binding_warnings(fold, knowledge),
    )


def _criterion_tracks(
    observations: dict[tuple[str, str], list[EvidenceObservation]], tz: ZoneInfo
) -> dict[str, dict[str, EvidenceTrack]]:
    tracks: dict[str, dict[str, EvidenceTrack]] = {}
    for (family_id, criterion_id), obs in sorted(observations.items()):
        tracks.setdefault(family_id, {})[criterion_id] = evaluate_track(criterion_id, obs, tz)
    return tracks


def _applied_concepts(knowledge: KnowledgeSnapshot) -> frozenset[str]:
    """Concepts with an applied task: their mastery needs an applied delayed pass."""
    return frozenset(
        c for i in knowledge.items if i.status != "sealed" for c in applied_concepts(i)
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
    fold: Fold, knowledge: KnowledgeSnapshot, warnings: list[str]
) -> list[tuple[AttemptRecord, Verdict]]:
    seen_items: set[str] = set()
    out: list[tuple[AttemptRecord, Verdict]] = []
    for draft in sorted(fold.drafts.values(), key=lambda d: d.seq):
        item = knowledge.item_revision(draft.item_id, draft.item_revision)
        if draft.commit is None or draft.commit_seq is None:
            out.append((_record(draft, item, Verdict(outcome="open"), False), Verdict("open")))
            continue
        exposure = fold.exposed.get(draft.item_id)
        fresh = draft.item_id not in seen_items and not (
            exposure is not None and exposure[0] < draft.commit_seq
        )
        seen_items.add(draft.item_id)
        flag_seq = fold.flagged.get((draft.item_id, draft.item_revision))
        verdict = effective_verdict(draft, item, flag_seq, warnings)
        out.append((_record(draft, item, verdict, fresh), verdict))
    return out


def _record(draft: AttemptDraft, item: Item | None, verdict: Verdict, fresh: bool) -> AttemptRecord:
    commit = draft.commit
    grade = verdict.grade
    return AttemptRecord(
        attempt_id=draft.attempt_id,
        item_id=draft.item_id,
        item_revision=draft.item_revision,
        family_id=item.family_id if item else None,
        concept_ids=list(item.concept_ids) if item else [],
        mode=draft.mode,
        variant=draft.variant,
        mock_id=draft.mock_id,
        grader_policy=draft.grader_policy,
        worksheet_id=draft.worksheet_id,
        entry_mode=draft.entry_mode,
        paper=draft.paper,
        issued_at=draft.issued_at,
        committed_at=commit.ts if commit else None,
        commit_seq=draft.commit_seq,
        committed_day=commit.study_day if commit else None,
        could_not_start=bool(commit and commit.could_not_start),
        answer_sha256=commit.answer_sha256 if commit else None,
        elapsed_s=commit.elapsed_s if commit else None,
        help_before_commit=list(draft.help_before),
        # Lesson practice sits beside the teaching: it can reach `supported`, never more.
        assisted=bool(draft.help_before) or draft.mode == "lesson",
        fresh=fresh,
        applied=bool(item and item.applied),  # the task spec, never the issue mode
        confidence=draft.confidence,
        revealed=draft.revealed,
        self_marked=list(draft.self_mark.criteria_met) if draft.self_mark else None,
        self_mark_skipped=draft.self_mark_skipped,
        keyed=answer_keyed(draft, item),
        outcome=verdict.outcome,
        unverified_reason=verdict.reason,
        verdict_source=verdict.source,
        criteria_met=sorted(verdict.criteria_met),
        criterion_outcomes=dict(sorted(verdict.outcomes.items())),
        named_error=grade.named_error if grade else None,
        error_severity=grade.error_severity if grade else None,
        correction_hint=grade.correction_hint if grade else None,
        superseded_errors=[g.named_error for g in verdict.superseded if g.named_error],
        verdict_timeline=[VerdictChange(seq=seq, outcome=o) for seq, o in verdict.timeline],
        correction_submitted=draft.correction is not None,
        correction_success=draft.correction.success if draft.correction else None,
    )


def _observe(record: AttemptRecord, passed: bool, applied: bool) -> EvidenceObservation:
    assert record.committed_at is not None
    return EvidenceObservation(
        attempt_id=record.attempt_id,
        ts=record.committed_at,
        day=record.committed_day,
        seq=record.commit_seq or 0,
        item_id=record.item_id,
        item_revision=record.item_revision,
        passed=passed,
        assisted=record.assisted,
        fresh=record.fresh,
        applied=applied,
        conditions=conditions(record),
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
