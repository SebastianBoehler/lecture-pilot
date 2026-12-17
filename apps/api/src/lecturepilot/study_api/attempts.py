"""Attempt lifecycle writes (sync; run in worker threads under the course lock).

Every step appends one event that `event_rules` checks against the log; side files only hold
content. Order of operations keeps the log authoritative: answer bytes are written before the
commit event that references them, and a commit is never acknowledged before it is durable.
"""

from __future__ import annotations

from zoneinfo import ZoneInfo

from fastapi import HTTPException

from lecturepilot.study.grading import GRADER_POLICY
from lecturepilot.study.events import (
    AnswerCommitted,
    ConfidenceRated,
    ItemIssued,
    ReferenceRevealed,
    SelfMarked,
    SelfMarkSkipped,
)
from lecturepilot.study.item_views import issuable
from lecturepilot.study.items import Item
from lecturepilot.study_api.answers import StoredAnswer, Upload, check_answer, store_images
from lecturepilot.study_api.attempt_meta import update_meta
from lecturepilot.study.learner_state import AttemptRecord
from lecturepilot.study.workflow import in_set, workflow_stage
from lecturepilot.study_api.attempt_views import CourseData, load, machine_grade
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.set_guard import open_set, set_of
from lecturepilot.study_api.store import StudyStore, new_id, now, write_json

LEARNER_MODES = frozenset({"placement", "new", "review", "probe", "mixed", "lesson"})


def open_attempt_on(data: CourseData, item_id: str) -> str | None:
    for record in data.state.attempts:
        if record.item_id == item_id and record.committed_at is None:
            return record.attempt_id
    return None


def unfinished_on(data: CourseData, item_id: str) -> str | None:
    """A committed practice attempt on the item whose next step is still the learner's."""
    for record in data.state.attempts:
        if record.item_id == item_id and workflow_stage(record, data.item_or_none(record)):
            return record.attempt_id
    return None


def issue(
    store: StudyStore,
    course_id: str,
    item: Item,
    mode: str,
    variant: str = "standard",
    *,
    attempt_id: str | None = None,
    entry_mode: str | None = None,
    set_data: CourseData | None = None,
    **meta,
) -> tuple[str, bool]:
    """Issue `item`, or return the open attempt on it when it was issued the same way. An
    attempt that belongs to an open mock or worksheet is never handed out elsewhere, a set
    never adopts an attempt that is open outside it, and an attempt opened in another mode,
    variant or revision (or answered but unfinished) is never silently reused. A set passes
    the attempt id it reserved in its record, which makes reissuing it idempotent."""
    if variant == "without_choices" and item.form != "mcq":
        variant = "standard"
    want = meta.get("mock_id") or meta.get("worksheet_id")
    with store.lock(course_id):
        data = set_data or load(store, course_id)
        if attempt_id is not None and any(a.attempt_id == attempt_id for a in data.state.attempts):
            return attempt_id, False
        existing = open_attempt_on(data, item.id)
        if existing is None and want is None:
            existing = unfinished_on(data, item.id)
        if existing is not None:
            record = data.record(existing)
            have = set_of(store, course_id, record)
            if have is not None or want is not None:
                if have == want:
                    return existing, False
                if have is not None:
                    raise open_set(store, course_id, record) or Conflict(
                        "This problem belongs to another set.", attempt_id=existing
                    )
                raise Conflict(
                    "This problem is open in another attempt. Finish that attempt first.",
                    attempt_id=existing,
                )
            same = (record.mode, record.variant, record.item_revision) == (
                mode,
                variant,
                item.revision,
            )
            if record.committed_at is None and same:
                return existing, False
            raise Conflict(
                f"You have this question open as {record.mode} practice. Finish it there.",
                code="attempt_open_elsewhere",
                attempt_id=existing,
                mode=record.mode or "new",
            )
        if not issuable(item, mode):
            raise HTTPException(409, f"This item cannot be practised now ({item.status}).")
        attempt_id = attempt_id or new_id("a")
        if meta:
            update_meta(
                data.paths, attempt_id, lambda m: [setattr(m, k, v) for k, v in meta.items()]
            )
        event = store.event(
            ItemIssued,
            course_id,
            item,
            attempt_id=attempt_id,
            mode=mode,
            variant=variant,
            mock_id=meta.get("mock_id"),
            worksheet_id=meta.get("worksheet_id"),
            paper=meta.get("paper_set") is not None,
            entry_mode=entry_mode,
            criteria_digest=item.private.criteria_digest(),
            grader_policy=GRADER_POLICY,
        )
        store.append(course_id, event)
        return attempt_id, True


def commit(
    store: StudyStore,
    course_id: str,
    attempt_id: str,
    answer: StoredAnswer,
    uploads: list[Upload],
) -> None:
    with store.lock(course_id):
        _commit(load(store, course_id), attempt_id, answer, uploads, validate=True)


def _commit(
    data: CourseData,
    attempt_id: str,
    answer: StoredAnswer,
    uploads: list[Upload],
    *,
    validate: bool,
) -> None:
    """Commit once. A set commits its frozen draft or paper placeholder as it stands."""
    store, course_id = data.store, data.course_id
    record = data.record(attempt_id)
    item = data.item_of(record)
    directory = data.paths.answer_dir(attempt_id)
    if record.committed_at is not None:
        if answer.digest() == record.answer_sha256:
            return  # identical retry
        raise Conflict(
            "This attempt was already committed with another answer.",
            code="answer_committed_elsewhere",
        )
    if validate:
        check_answer(answer, item, attempt_id, record.variant)
    store_images(directory, uploads, data.paths.root)
    write_json(directory / "answer.json", answer.model_dump(mode="json"))
    at = now()
    elapsed = int((at - record.issued_at).total_seconds()) if record.issued_at else 0
    zone = store.timezone()
    event = store.event(
        AnswerCommitted,
        course_id,
        item,
        ts=at,
        attempt_id=attempt_id,
        answer_ref=f"answers/{attempt_id}/answer.json",
        answer_sha256=answer.digest(),
        could_not_start=answer.could_not_start,
        elapsed_s=max(0, elapsed),
        study_day=at.astimezone(ZoneInfo(zone)).date(),
        study_timezone=zone,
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
        _rate(data, record, confidence)


def _rate(data: CourseData, record: AttemptRecord, confidence: int) -> None:
    store, course_id, attempt_id = data.store, data.course_id, record.attempt_id
    if record.confidence is not None:
        if record.confidence == confidence:
            return
        raise HTTPException(409, "Confidence was already rated.")
    if feedback_started(data, attempt_id):
        raise HTTPException(409, "Confidence must be rated before any feedback.")
    item = data.item_of(record)
    store.append(
        course_id,
        store.event(ConfidenceRated, course_id, item, attempt_id=attempt_id, confidence=confidence),
    )


def require_confidence(record: AttemptRecord) -> None:
    """Outside sets, an answered attempt is rated before its reference or post-commit help."""
    if record.confidence is None and not record.could_not_start and not in_set(record):
        raise Conflict(
            "Rate your confidence first: how sure are you of this answer?",
            code="confidence_required",
            attempt_id=record.attempt_id,
        )


def reveal(store: StudyStore, course_id: str, attempt_id: str) -> None:
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        if record.committed_at is None:
            raise HTTPException(409, "Commit an answer before the reference is shown.")
        _reveal(data, record)


def _reveal(data: CourseData, record: AttemptRecord) -> None:
    store, course_id, attempt_id = data.store, data.course_id, record.attempt_id
    if record.revealed:
        return
    require_confidence(record)
    item = data.item_of(record)
    store.append(course_id, store.event(ReferenceRevealed, course_id, item, attempt_id=attempt_id))


def close_set_attempt(
    data: CourseData, aid: str, answer: StoredAnswer, uploads: list[Upload], rating: int | None
) -> None:
    """The caller holds the course lock. Only the frozen answer and pre-close state
    determine which writes remain after an interrupted close."""
    record = data.record(aid)
    if not in_set(record):
        raise HTTPException(409, "This attempt does not belong to a set.")
    _commit(data, aid, answer, uploads, validate=False)
    if rating is not None and not answer.could_not_start and not record.revealed:
        _rate(data, record, rating)
    _reveal(data, record)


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
        if record.self_marked is not None or record.self_mark_skipped:
            raise HTTPException(409, "This attempt was already self-marked.")
        if record.keyed:
            raise HTTPException(409, "The answer key already settled this attempt.")
        item = data.item_of(record)
        if criteria_met is None:
            if record.paper:
                raise Conflict(
                    "Mark your paper answer against the checklist first.",
                    code="self_grade_required",
                )
            store.append(
                course_id, store.event(SelfMarkSkipped, course_id, item, attempt_id=attempt_id)
            )
            return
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
