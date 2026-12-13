"""Fold an ordered event stream into per-attempt drafts plus course-level side facts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from lecturepilot.study.events import (
    AnswerCommitted,
    ConfidenceRated,
    CorrectionSubmitted,
    Graded,
    GradeDisputed,
    GradeResolved,
    HelpOpened,
    ItemFlagged,
    ItemIssued,
    PlanOverridden,
    ReferenceRevealed,
    SelfMarked,
    StudyEvent,
)
from lecturepilot.study.learner_state import HelpRecord

_SELF_EXPOSING_HELP = frozenset({"worked_step", "solution"})


@dataclass
class AttemptDraft:
    attempt_id: str
    item_id: str
    item_revision: int
    mode: str | None = None
    issued_at: datetime | None = None
    commit: AnswerCommitted | None = None
    help_before: list[str] = field(default_factory=list)
    confidence: int | None = None
    feedback_started: bool = False
    revealed: bool = False
    self_mark: SelfMarked | None = None
    grades: list[Graded] = field(default_factory=list)
    disputes: list[GradeDisputed] = field(default_factory=list)
    resolutions: list[GradeResolved] = field(default_factory=list)
    correction: CorrectionSubmitted | None = None


@dataclass
class Fold:
    drafts: dict[str, AttemptDraft] = field(default_factory=dict)
    help: list[HelpRecord] = field(default_factory=list)
    exposed: dict[str, datetime] = field(default_factory=dict)
    flagged: list[tuple[str, int]] = field(default_factory=list)
    placement_skipped: bool = False
    course_minutes: int | None = None
    warnings: list[str] = field(default_factory=list)

    def expose(self, item_id: str | None, ts: datetime) -> None:
        if item_id and item_id not in self.exposed:
            self.exposed[item_id] = ts


def fold_events(events: list[StudyEvent]) -> Fold:
    fold = Fold()
    for event in events:
        _apply(fold, event)
    return fold


def _committed_draft(fold: Fold, event: StudyEvent, attempt_id: str) -> AttemptDraft | None:
    draft = fold.drafts.get(attempt_id)
    if draft is None or draft.commit is None:
        fold.warnings.append(f"{event.type} {event.event_id} ignored: attempt not committed")
        return None
    return draft


def _apply(fold: Fold, event: StudyEvent) -> None:
    if isinstance(event, ItemIssued):
        if event.attempt_id in fold.drafts:
            fold.warnings.append(f"duplicate issue of attempt {event.attempt_id} ignored")
            return
        fold.drafts[event.attempt_id] = AttemptDraft(
            attempt_id=event.attempt_id,
            item_id=event.item_id or "",
            item_revision=event.item_revision or 1,
            mode=event.mode,
            issued_at=event.ts,
        )
    elif isinstance(event, HelpOpened):
        _apply_help(fold, event)
    elif isinstance(event, AnswerCommitted):
        _apply_commit(fold, event)
    elif isinstance(event, ConfidenceRated):
        draft = _committed_draft(fold, event, event.attempt_id)
        if draft is None:
            return
        if draft.feedback_started or draft.confidence is not None:
            fold.warnings.append(f"confidence for {event.attempt_id} after feedback ignored")
            return
        draft.confidence = event.confidence
    elif isinstance(event, ReferenceRevealed):
        draft = fold.drafts.get(event.attempt_id)
        if draft is None:
            fold.warnings.append(f"reveal {event.event_id} ignored: unknown attempt")
            return
        fold.expose(draft.item_id, event.ts)
        if draft.commit is None:
            draft.help_before.append("solution")  # revealed before committing: assisted
        else:
            draft.revealed = draft.feedback_started = True
    elif isinstance(event, SelfMarked):
        if draft := _committed_draft(fold, event, event.attempt_id):
            draft.self_mark = event
    elif isinstance(event, Graded):
        if draft := _committed_draft(fold, event, event.attempt_id):
            draft.grades.append(event)
            draft.feedback_started = True
    elif isinstance(event, GradeDisputed):
        if draft := _committed_draft(fold, event, event.attempt_id):
            draft.disputes.append(event)
    elif isinstance(event, GradeResolved):
        if draft := _committed_draft(fold, event, event.attempt_id):
            draft.resolutions.append(event)
    elif isinstance(event, CorrectionSubmitted):
        if draft := _committed_draft(fold, event, event.attempt_id):
            draft.correction = event
    elif isinstance(event, ItemFlagged):
        key = (event.item_id or "", event.item_revision or 1)
        if key not in fold.flagged:
            fold.flagged.append(key)
    elif isinstance(event, PlanOverridden):
        if event.action == "skip_placement":
            fold.placement_skipped = True
        elif event.action == "set_course_minutes":
            fold.course_minutes = event.minutes


def _apply_help(fold: Fold, event: HelpOpened) -> None:
    fold.help.append(
        HelpRecord(
            ts=event.ts,
            level=event.level,
            before_commit=event.before_commit,
            attempt_id=event.attempt_id,
            item_id=event.item_id,
        )
    )
    fold.expose(event.source_item_id, event.ts)
    if event.level in _SELF_EXPOSING_HELP and event.source_item_id is None:
        fold.expose(event.item_id, event.ts)
    if not event.before_commit or event.attempt_id is None:
        return
    draft = fold.drafts.get(event.attempt_id)
    if draft is None:
        fold.warnings.append(f"help {event.event_id} names unknown attempt {event.attempt_id}")
    elif draft.commit is not None:
        fold.warnings.append(f"help {event.event_id} marked before commit arrived after it")
    else:
        draft.help_before.append(event.level)


def _apply_commit(fold: Fold, event: AnswerCommitted) -> None:
    draft = fold.drafts.get(event.attempt_id)
    item_id, revision = event.item_id or "", event.item_revision or 1
    if draft is None:
        fold.warnings.append(f"attempt {event.attempt_id} committed without an issue event")
        draft = AttemptDraft(attempt_id=event.attempt_id, item_id=item_id, item_revision=revision)
        fold.drafts[event.attempt_id] = draft
    if draft.commit is not None:
        fold.warnings.append(f"second commit of attempt {event.attempt_id} ignored")
        return
    if (draft.item_id, draft.item_revision) != (item_id, revision):
        fold.warnings.append(f"attempt {event.attempt_id} committed for a different item")
        draft.item_id, draft.item_revision = item_id, revision
    draft.commit = event
