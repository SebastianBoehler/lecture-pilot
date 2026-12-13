"""Write-time attempt binding: checked under the event-log lock before an append.

Every attempt-bound event must name an attempt that was issued, for the same item and
revision. Issuance, help and commit are serialised by the lock, so the before/after-commit
state of an attempt is a fact of the log, never a client claim. Outside mocks and
worksheets, an answered attempt is rated for confidence before its reference or any
post-commit help, and paper attempts are never released by a self-mark skip. Replay still
tolerates historical logs that predate these rules (see `attempt_fold`).
"""

from __future__ import annotations

from dataclasses import dataclass

from lecturepilot.study.events import (
    AnswerCommitted,
    ConfidenceRated,
    CorrectionSubmitted,
    Graded,
    GradeDisputed,
    GradeResolved,
    HelpOpened,
    ItemIssued,
    ReferenceRevealed,
    SelfMarked,
    SelfMarkSkipped,
    StudyEvent,
)

SET_MODES = frozenset({"mock", "sealed_mock", "worksheet"})
_AFTER_COMMIT = (
    ConfidenceRated,
    SelfMarked,
    SelfMarkSkipped,
    Graded,
    GradeDisputed,
    GradeResolved,
    CorrectionSubmitted,
)


class EventRejectedError(ValueError):
    """The event contradicts the stored log (unknown attempt, wrong item, wrong phase)."""


@dataclass
class _Attempt:
    item: tuple[str | None, int | None]
    in_set: bool = False
    paper: bool = False
    committed: bool = False
    answered: bool = False  # committed with an answer (not "could not start")
    rated: bool = False
    feedback: bool = False  # reference shown or post-commit help opened

    @property
    def needs_rating(self) -> bool:
        return self.answered and not self.rated and not self.in_set


def _index(existing: list[StudyEvent]) -> dict[str, _Attempt]:
    attempts: dict[str, _Attempt] = {}
    for event in existing:
        if isinstance(event, ItemIssued):
            if event.attempt_id not in attempts:
                in_set = event.mode in SET_MODES or bool(event.mock_id or event.worksheet_id)
                attempts[event.attempt_id] = _Attempt(
                    (event.item_id, event.item_revision), in_set=in_set, paper=event.paper
                )
            continue
        attempt = attempts.get(getattr(event, "attempt_id", None) or "")
        if attempt is None:
            continue
        if isinstance(event, AnswerCommitted):
            attempt.committed, attempt.answered = True, not event.could_not_start
        elif isinstance(event, ConfidenceRated):
            attempt.rated = True
        elif isinstance(event, ReferenceRevealed) or (
            isinstance(event, HelpOpened) and not event.before_commit
        ):
            attempt.feedback = attempt.feedback or attempt.committed
    return attempts


def _bound(attempts: dict[str, _Attempt], event: StudyEvent, attempt_id: str) -> _Attempt:
    attempt = attempts.get(attempt_id)
    if attempt is None:
        raise EventRejectedError(f"{event.type} names attempt {attempt_id}, which was not issued")
    if event.item_id is not None and (event.item_id, event.item_revision) != attempt.item:
        raise EventRejectedError(
            f"{event.type} names {event.item_id}@{event.item_revision} but attempt "
            f"{attempt_id} was issued for {attempt.item[0]}@{attempt.item[1]}"
        )
    return attempt


def check_append(existing: list[StudyEvent], event: StudyEvent) -> None:
    """Raise `EventRejectedError` when `event` may not follow `existing`."""
    attempts = _index(existing)
    if isinstance(event, ItemIssued):
        if event.attempt_id in attempts:
            raise EventRejectedError(f"attempt {event.attempt_id} was already issued")
        key = (event.item_id, event.item_revision)
        for attempt_id, attempt in attempts.items():
            if attempt.item == key and not attempt.committed:
                raise EventRejectedError(
                    f"{event.item_id}@{event.item_revision} already has open attempt "
                    f"{attempt_id}: resume it instead of issuing the item again"
                )
    elif isinstance(event, AnswerCommitted):
        if _bound(attempts, event, event.attempt_id).committed:
            raise EventRejectedError(f"attempt {event.attempt_id} is already committed")
    elif isinstance(event, HelpOpened):
        _check_help(attempts, event)
    elif isinstance(event, ReferenceRevealed):
        _require_rating(_bound(attempts, event, event.attempt_id), event)
    elif isinstance(event, _AFTER_COMMIT):
        attempt = _bound(attempts, event, event.attempt_id)
        if not attempt.committed:
            raise EventRejectedError(
                f"{event.type} for attempt {event.attempt_id} arrived before its commit"
            )
        if isinstance(event, ConfidenceRated) and attempt.feedback:
            raise EventRejectedError(f"confidence for {event.attempt_id} came after feedback")
        if isinstance(event, SelfMarkSkipped) and attempt.paper:
            raise EventRejectedError(f"paper attempt {event.attempt_id} cannot skip the self-mark")


def _require_rating(attempt: _Attempt, event: StudyEvent) -> None:
    if attempt.needs_rating:
        raise EventRejectedError(
            f"{event.type} for {event.attempt_id} needs a confidence rating first"  # type: ignore[union-attr]
        )


def _check_help(attempts: dict[str, _Attempt], event: HelpOpened) -> None:
    if event.attempt_id is None:
        open_ids = [
            attempt_id
            for attempt_id, attempt in attempts.items()
            if event.item_id is not None
            and attempt.item[0] == event.item_id
            and not attempt.committed
        ]
        if open_ids:
            raise EventRejectedError(
                f"help on {event.item_id} must name its open attempt {open_ids[0]}"
            )
        return
    attempt = _bound(attempts, event, event.attempt_id)
    if not event.before_commit and attempt.committed:
        _require_rating(attempt, event)
    if event.before_commit == attempt.committed:
        phase = "after" if attempt.committed else "before"
        raise EventRejectedError(
            f"help {event.event_id} claims before_commit={event.before_commit} but arrived "
            f"{phase} the commit of attempt {event.attempt_id}"
        )
