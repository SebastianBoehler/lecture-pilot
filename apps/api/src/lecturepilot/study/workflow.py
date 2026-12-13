"""The learner's next required step on a committed practice attempt (pure, from replay).

An answered attempt is rated for confidence, then revealed, then self-marked (or the
self-mark is skipped; an attempt the answer key settled needs none), and a wrong result is corrected once (a wrong MCQ choice until the
right option is chosen). Attempts of mocks and worksheets finish through their set.
"""

from __future__ import annotations

from typing import Literal

from lecturepilot.study.items import Item
from lecturepilot.study.learner_state import AttemptRecord

SET_MODES = frozenset({"mock", "sealed_mock", "worksheet"})
WorkflowStage = Literal["rate_confidence", "reveal", "self_mark", "correct"]


def in_set(record: AttemptRecord) -> bool:
    return record.mode in SET_MODES or bool(record.mock_id or record.worksheet_id)


def correction_due(record: AttemptRecord, item: Item | None) -> bool:
    """One correction after a published wrong result; none for disputed or pending grades."""
    if record.could_not_start or item is None or record.committed_at is None:
        return False
    if record.verified:
        wrong = record.outcome != "passed" or bool(record.named_error)
    elif record.unverified_reason == "self-marked only":
        wrong = set(record.self_marked or []) != item.private.criterion_ids()
    else:
        return False
    if not wrong or not record.correction_submitted:
        return wrong
    return item.form == "mcq" and not record.correction_success


def self_mark_due(record: AttemptRecord) -> bool:
    return not (
        record.could_not_start
        or record.keyed
        or record.self_marked is not None
        or record.self_mark_skipped
    )


def workflow_stage(record: AttemptRecord, item: Item | None) -> WorkflowStage | None:
    if record.committed_at is None or in_set(record):
        return None
    if not record.revealed:
        if not record.could_not_start and record.confidence is None:
            return "rate_confidence"
        return "reveal"
    if self_mark_due(record):
        return "self_mark"
    return "correct" if correction_due(record, item) else None


def review_pending(record: AttemptRecord, item: Item | None) -> bool:
    """An attempt of a closed set that still waits for its self-grade or a due correction."""
    if record.committed_at is None:
        return True
    if self_mark_due(record):
        return True
    return correction_due(record, item)
