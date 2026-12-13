"""Write-time attempt binding: checked under the event-log lock before an append.

Every attempt-bound event must name an attempt that was issued, for the same item and
revision. Issuance, help and commit are serialised by the lock, so the before/after-commit
state of an attempt is a fact of the log, never a client claim. Replay still tolerates
historical logs that predate these rules (see `attempt_fold`).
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
    StudyEvent,
)

_AFTER_COMMIT = (
    ConfidenceRated,
    SelfMarked,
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
    committed: bool = False


def _index(existing: list[StudyEvent]) -> dict[str, _Attempt]:
    attempts: dict[str, _Attempt] = {}
    for event in existing:
        if isinstance(event, ItemIssued) and event.attempt_id not in attempts:
            attempts[event.attempt_id] = _Attempt((event.item_id, event.item_revision))
        elif isinstance(event, AnswerCommitted) and event.attempt_id in attempts:
            attempts[event.attempt_id].committed = True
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
        _bound(attempts, event, event.attempt_id)
    elif isinstance(event, _AFTER_COMMIT):
        if not _bound(attempts, event, event.attempt_id).committed:
            raise EventRejectedError(
                f"{event.type} for attempt {event.attempt_id} arrived before its commit"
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
    if event.before_commit == attempt.committed:
        phase = "after" if attempt.committed else "before"
        raise EventRejectedError(
            f"help {event.event_id} claims before_commit={event.before_commit} but arrived "
            f"{phase} the commit of attempt {event.attempt_id}"
        )
