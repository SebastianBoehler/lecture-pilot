"""Attempt lifecycle writes (sync; run in worker threads under the course lock).

Every step appends one event that `event_rules` checks against the log; side files only hold
content. Order of operations keeps the log authoritative: answer bytes are written before the
commit event that references them, and a commit is never acknowledged before it is durable.
"""

from __future__ import annotations

from fastapi import HTTPException

from lecturepilot.study.events import (
    AnswerCommitted,
    ConfidenceRated,
    GradeDisputed,
    GradeResolved,
    ItemIssued,
    ReferenceRevealed,
    SelfMarked,
)
from lecturepilot.study.item_views import issuable
from lecturepilot.study.items import Item
from lecturepilot.study_api.answers import StoredAnswer, Upload, check_answer, store_images
from lecturepilot.study_api.attempt_meta import read_meta, update_meta
from lecturepilot.study_api.attempt_views import CourseData, load, machine_grade
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.set_guard import open_set
from lecturepilot.study_api.store import StudyStore, new_id, now, read_json, write_json

LEARNER_MODES = frozenset({"placement", "new", "review", "probe", "mixed", "lesson"})


def open_attempt_on(data: CourseData, item_id: str) -> str | None:
    for record in data.state.attempts:
        if record.item_id == item_id and record.committed_at is None:
            return record.attempt_id
    return None


def issue(
    store: StudyStore,
    course_id: str,
    item: Item,
    mode: str,
    variant: str = "standard",
    **meta,
) -> tuple[str, bool]:
    """Issue `item`, or return the open attempt on it. An attempt that belongs to an open
    mock or worksheet is never handed out elsewhere, and a set never adopts an attempt that
    is open outside it."""
    with store.lock(course_id):
        data = load(store, course_id)
        existing = open_attempt_on(data, item.id)
        if existing is not None:
            current = read_meta(data.paths, existing)
            have = current.mock_id or current.worksheet_id
            want = meta.get("mock_id") or meta.get("worksheet_id")
            if have == want:
                return existing, False
            if have is not None:
                raise open_set(store, course_id, current) or Conflict(
                    "This problem belongs to another set.", attempt_id=existing
                )
            raise Conflict(
                "This problem is open in another attempt. Finish that attempt first.",
                attempt_id=existing,
            )
        if not issuable(item, mode):
            raise HTTPException(409, f"This item cannot be practised now ({item.status}).")
        if variant == "without_choices" and item.form != "mcq":
            variant = "standard"
        attempt_id = new_id("a")
        if meta:
            update_meta(
                data.paths, attempt_id, lambda m: [setattr(m, k, v) for k, v in meta.items()]
            )
        event = store.event(
            ItemIssued, course_id, item, attempt_id=attempt_id, mode=mode, variant=variant
        )
        store.append(course_id, event)
        return attempt_id, True


def commit(
    store: StudyStore,
    course_id: str,
    attempt_id: str,
    answer: StoredAnswer,
    uploads: list[Upload],
    *,
    validate: bool = True,
) -> None:
    """Commit once (an identical retry is a no-op). Sets commit with `validate=False`:
    paper answers live on paper and exam drafts are committed as they stand."""
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        item = data.item_of(record)
        directory = data.paths.answer_dir(attempt_id)
        if record.committed_at is not None:
            stored = read_json(directory / "answer.json")
            if stored is not None and StoredAnswer.model_validate(stored) == answer:
                return  # identical retry
            raise HTTPException(409, "This attempt was already committed with another answer.")
        if validate:
            check_answer(answer, item, attempt_id, record.variant)
        store_images(directory, uploads)
        write_json(directory / "answer.json", answer.model_dump(mode="json"))
        elapsed = int((now() - record.issued_at).total_seconds()) if record.issued_at else 0
        event = store.event(
            AnswerCommitted,
            course_id,
            item,
            attempt_id=attempt_id,
            answer_ref=f"answers/{attempt_id}/answer.json",
            answer_sha256=answer.digest(),
            could_not_start=answer.could_not_start,
            elapsed_s=max(0, elapsed),
        )
        store.append(course_id, event)


def feedback_started(data: CourseData, attempt_id: str) -> bool:
    record = data.record(attempt_id)
    after_help = any(h.attempt_id == attempt_id and not h.before_commit for h in data.state.help)
    return record.revealed or after_help or machine_grade(data, attempt_id) is not None


def rate(store: StudyStore, course_id: str, attempt_id: str, confidence: int) -> None:
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        if record.committed_at is None:
            raise HTTPException(409, "Commit an answer before rating your confidence.")
        if record.could_not_start:
            raise HTTPException(409, "There is no answer to rate.")
        if record.confidence is not None:
            if record.confidence == confidence:
                return
            raise HTTPException(409, "Confidence was already rated.")
        if feedback_started(data, attempt_id):
            raise HTTPException(409, "Confidence must be rated before any feedback.")
        item = data.item_of(record)
        store.append(
            course_id,
            store.event(
                ConfidenceRated, course_id, item, attempt_id=attempt_id, confidence=confidence
            ),
        )


def reveal(store: StudyStore, course_id: str, attempt_id: str) -> None:
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        if record.committed_at is None:
            raise HTTPException(409, "Commit an answer before the reference is shown.")
        if record.revealed:
            return
        item = data.item_of(record)
        store.append(
            course_id, store.event(ReferenceRevealed, course_id, item, attempt_id=attempt_id)
        )


def self_mark(
    store: StudyStore,
    course_id: str,
    attempt_id: str,
    criteria_met: list[str] | None,
    *,
    points: float | None = None,
) -> None:
    """Save the learner's criterion checklist (once), or record an explicit skip."""
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        if not record.revealed:
            raise HTTPException(409, "The criteria are shown after the reveal.")
        meta = read_meta(data.paths, attempt_id)
        if record.self_marked is not None or meta.self_mark_skipped_at:
            raise HTTPException(409, "This attempt was already self-marked.")
        if criteria_met is None:
            update_meta(data.paths, attempt_id, lambda m: setattr(m, "self_mark_skipped_at", _ts()))
            return
        item = data.item_of(record)
        unknown = set(criteria_met) - item.private.criterion_ids()
        if unknown or len(set(criteria_met)) != len(criteria_met):
            raise HTTPException(422, "criteria_met must name rubric criteria once each.")
        if points is not None:
            update_meta(data.paths, attempt_id, lambda m: setattr(m, "self_points", points))
        store.append(
            course_id,
            store.event(
                SelfMarked, course_id, item, attempt_id=attempt_id, criteria_met=criteria_met
            ),
        )


def dispute(store: StudyStore, course_id: str, attempt_id: str, reason: str | None) -> None:
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        if machine_grade(data, attempt_id) is None and record.self_marked is None:
            raise HTTPException(409, "There is no grade to dispute yet.")
        item = data.item_of(record)
        store.append(
            course_id,
            store.event(
                GradeDisputed, course_id, item, attempt_id=attempt_id, reason=(reason or None)
            ),
        )


def resolve(
    store: StudyStore,
    course_id: str,
    attempt_id: str,
    resolution: str,
    criteria_met: list[str] | None,
) -> None:
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        item = data.item_of(record)
        if resolution == "overturned":
            if criteria_met is None or not set(criteria_met) <= item.private.criterion_ids():
                raise HTTPException(422, "An overturned grade needs criteria_met from the rubric.")
        else:
            criteria_met = None
        if record.unverified_reason not in (
            "disputed",
            "uncertain grade",
            "grade does not match rubric",
        ):
            raise HTTPException(409, "There is nothing to adjudicate on this attempt.")
        store.append(
            course_id,
            store.event(
                GradeResolved,
                course_id,
                item,
                attempt_id=attempt_id,
                resolution=resolution,
                criteria_met=criteria_met,
            ),
        )


def _ts() -> str:
    return now().isoformat()
