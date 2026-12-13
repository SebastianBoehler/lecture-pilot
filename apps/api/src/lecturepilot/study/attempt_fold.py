"""Fold an ordered event stream into per-attempt drafts plus course-level side facts.

Every event carries its position `seq` in the replay order (timestamp, then log order), so
equal timestamps never reorder commits, exposures or adjudication. An attempt is bound to the
item, revision, mode and variant it was issued with; events naming another item are ignored
and a commit without a matching issue is kept but can never earn credit or count as failure.
Help timing is derived from the log, not from the client's `before_commit` claim: any help on
an item before a commit of that item (from any tab or attempt) makes the commit assisted.
"""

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
    SelfMarkSkipped,
    StudyEvent,
)
from lecturepilot.study.learner_state import HelpRecord

_SELF_EXPOSING_HELP = frozenset({"worked_step", "solution"})
GradingEvent = Graded | SelfMarked | GradeDisputed | GradeResolved


@dataclass
class AttemptDraft:
    attempt_id: str
    item_id: str
    item_revision: int
    mode: str | None = None
    variant: str = "standard"
    mock_id: str | None = None
    worksheet_id: str | None = None
    entry_mode: str | None = None
    paper: bool = False
    issued_at: datetime | None = None
    issue_seq: int | None = None
    criteria_digest: str | None = None  # rubric meaning bound at issue (None: legacy issue)
    grader_policy: str | None = None
    commit: AnswerCommitted | None = None
    commit_seq: int | None = None
    binding_error: str | None = None
    help_before: list[str] = field(default_factory=list)
    confidence: int | None = None
    feedback_started: bool = False
    revealed: bool = False
    self_mark: SelfMarked | None = None
    self_mark_skipped: bool = False
    marks: list[tuple[int, GradingEvent]] = field(default_factory=list)
    correction: CorrectionSubmitted | None = None

    @property
    def seq(self) -> int:
        value = self.commit_seq if self.commit_seq is not None else self.issue_seq
        assert value is not None
        return value


@dataclass
class Fold:
    drafts: dict[str, AttemptDraft] = field(default_factory=dict)
    help: list[HelpRecord] = field(default_factory=list)
    item_help: dict[str, list[tuple[int, str]]] = field(default_factory=dict)
    exposed: dict[str, tuple[int, datetime]] = field(default_factory=dict)
    flagged: dict[tuple[str, int], int] = field(default_factory=dict)
    placement_skipped: bool = False
    course_minutes: int | None = None
    deprioritised: set[str] = field(default_factory=set)
    relevance: dict[str, str] = field(default_factory=dict)  # concept id -> not "normal"
    warnings: list[str] = field(default_factory=list)

    def expose(self, item_id: str | None, seq: int, ts: datetime) -> None:
        if item_id and item_id not in self.exposed:
            self.exposed[item_id] = (seq, ts)

    def note_help(self, item_id: str | None, seq: int, level: str) -> None:
        if item_id:
            self.item_help.setdefault(item_id, []).append((seq, level))

    def open_on(self, item_id: str | None) -> bool:
        return any(d.item_id == item_id and d.commit is None for d in self.drafts.values())


def fold_events(events: list[StudyEvent]) -> Fold:
    fold = Fold()
    for seq, event in enumerate(events):
        _apply(fold, seq, event)
    return fold


def _bound(
    fold: Fold, event: StudyEvent, attempt_id: str | None, *, committed: bool
) -> AttemptDraft | None:
    draft = fold.drafts.get(attempt_id or "")
    if draft is None:
        fold.warnings.append(f"{event.type} {event.event_id} ignored: unknown attempt")
        return None
    if event.item_id is not None and (event.item_id, event.item_revision) != (
        draft.item_id,
        draft.item_revision,
    ):
        fold.warnings.append(f"{event.type} {event.event_id} ignored: names a different item")
        return None
    if committed and draft.commit is None:
        fold.warnings.append(f"{event.type} {event.event_id} ignored: attempt not committed")
        return None
    return draft


def _apply(fold: Fold, seq: int, event: StudyEvent) -> None:
    if isinstance(event, ItemIssued):
        if event.attempt_id in fold.drafts:
            fold.warnings.append(f"duplicate issue of attempt {event.attempt_id} ignored")
            return
        fold.drafts[event.attempt_id] = AttemptDraft(
            attempt_id=event.attempt_id,
            item_id=event.item_id or "",
            item_revision=event.item_revision or 1,
            mode=event.mode,
            variant=event.variant,
            mock_id=event.mock_id,
            worksheet_id=event.worksheet_id,
            entry_mode=event.entry_mode,
            paper=event.paper,
            issued_at=event.ts,
            issue_seq=seq,
            criteria_digest=event.criteria_digest,
            grader_policy=event.grader_policy,
        )
    elif isinstance(event, HelpOpened):
        _apply_help(fold, seq, event)
    elif isinstance(event, AnswerCommitted):
        _apply_commit(fold, seq, event)
    elif isinstance(event, ConfidenceRated):
        draft = _bound(fold, event, event.attempt_id, committed=True)
        if draft is None:
            return
        if draft.feedback_started or draft.confidence is not None:
            fold.warnings.append(f"confidence for {event.attempt_id} after feedback ignored")
            return
        draft.confidence = event.confidence
    elif isinstance(event, ReferenceRevealed):
        draft = _bound(fold, event, event.attempt_id, committed=False)
        if draft is None:
            return
        fold.expose(draft.item_id, seq, event.ts)
        if draft.commit is None:
            fold.note_help(draft.item_id, seq, "solution")  # revealed before committing
        else:
            draft.revealed = draft.feedback_started = True
    elif isinstance(event, (Graded, SelfMarked, GradeDisputed, GradeResolved)):
        if draft := _bound(fold, event, event.attempt_id, committed=True):
            draft.marks.append((seq, event))
            if isinstance(event, SelfMarked):
                draft.self_mark = event
            if isinstance(event, Graded):
                draft.feedback_started = True
    elif isinstance(event, SelfMarkSkipped):
        if draft := _bound(fold, event, event.attempt_id, committed=True):
            draft.self_mark_skipped = not draft.paper
    elif isinstance(event, CorrectionSubmitted):
        if draft := _bound(fold, event, event.attempt_id, committed=True):
            draft.correction = event
    elif isinstance(event, ItemFlagged):
        fold.flagged.setdefault((event.item_id or "", event.item_revision or 1), seq)
    elif isinstance(event, PlanOverridden):
        if event.action == "skip_placement":
            fold.placement_skipped = True
        elif event.action == "set_course_minutes":
            fold.course_minutes = event.minutes
        elif event.action == "deprioritise":
            fold.deprioritised |= set(event.concept_ids or [])
        elif event.action == "reprioritise":
            fold.deprioritised -= set(event.concept_ids or [])
        elif event.action == "set_relevance":
            for concept_id in event.concept_ids or []:
                if event.relevance == "normal":
                    fold.relevance.pop(concept_id, None)
                else:
                    fold.relevance[concept_id] = event.relevance or "normal"


def _apply_help(fold: Fold, seq: int, event: HelpOpened) -> None:
    draft = None
    if event.attempt_id is not None:
        draft = _bound(fold, event, event.attempt_id, committed=False)
    item_id = draft.item_id if draft else event.item_id
    if draft is not None:
        before = draft.commit is None
    else:
        before = fold.open_on(item_id)
    if before != event.before_commit:
        fold.warnings.append(
            f"help {event.event_id} claims before_commit={event.before_commit}; "
            f"the log says {before}"
        )
    fold.help.append(
        HelpRecord(
            ts=event.ts,
            level=event.level,
            before_commit=before,
            attempt_id=event.attempt_id,
            item_id=item_id,
        )
    )
    fold.note_help(item_id, seq, event.level)
    fold.expose(event.source_item_id, seq, event.ts)
    if event.level in _SELF_EXPOSING_HELP and event.source_item_id is None:
        fold.expose(item_id, seq, event.ts)
    if draft is not None and draft.commit is not None:
        draft.feedback_started = True  # any help after the commit is feedback


def _apply_commit(fold: Fold, seq: int, event: AnswerCommitted) -> None:
    draft = fold.drafts.get(event.attempt_id)
    item_id, revision = event.item_id or "", event.item_revision or 1
    if draft is None:
        fold.warnings.append(f"attempt {event.attempt_id} committed without an issue event")
        draft = AttemptDraft(attempt_id=event.attempt_id, item_id=item_id, item_revision=revision)
        draft.binding_error = "committed without an issue event"
        fold.drafts[event.attempt_id] = draft
    if draft.commit is not None:
        fold.warnings.append(f"second commit of attempt {event.attempt_id} ignored")
        return
    if (draft.item_id, draft.item_revision) != (item_id, revision):
        fold.warnings.append(f"attempt {event.attempt_id} committed for a different item")
        draft.binding_error = "committed for a different item than issued"
    draft.commit, draft.commit_seq = event, seq
    draft.help_before = [level for s, level in fold.item_help.get(draft.item_id, []) if s < seq]
