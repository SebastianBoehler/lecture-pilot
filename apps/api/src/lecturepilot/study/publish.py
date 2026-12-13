"""The learner-facing view of the log: a completed grade stays private until the self-mark.

The learner's criterion checklist is an independent calibration signal, so a machine grade
(and any dispute or resolution of it) is held back until the attempt's self-mark is saved or
explicitly skipped. A certain answer-key grade (MCQ, ordering, exact numeric) is released at
once: the key settled the attempt, so there is no self-mark to protect. Every projection (attempt and grade views, set results, progress,
diagnostics, the planner) replays `published(events)`, so the result is released to all of
them at once. A skip never releases a paper attempt: paper evidence needs the self-grade.
The raw log stays authoritative for writers (grade jobs, adjudication checks).
"""

from __future__ import annotations

from lecturepilot.study.events import (
    AnswerCommitted,
    Graded,
    GradeDisputed,
    GradeResolved,
    ItemIssued,
    SelfMarked,
    SelfMarkSkipped,
    StudyEvent,
)

HELD = (Graded, GradeDisputed, GradeResolved)


def released_attempts(events: list[StudyEvent]) -> set[str]:
    paper: set[str] = set()
    released: set[str] = set()
    for event in events:
        if isinstance(event, ItemIssued) and event.paper:
            paper.add(event.attempt_id)
        elif (
            isinstance(event, SelfMarked)
            or (isinstance(event, AnswerCommitted) and event.could_not_start)
            or (
                isinstance(event, Graded)
                and event.grader == "deterministic"
                and not event.uncertain
            )
        ):
            released.add(event.attempt_id)
        elif isinstance(event, SelfMarkSkipped) and event.attempt_id not in paper:
            released.add(event.attempt_id)
    return released


def published(events: list[StudyEvent]) -> list[StudyEvent]:
    released = released_attempts(events)
    return [e for e in events if not isinstance(e, HELD) or e.attempt_id in released]
