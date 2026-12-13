"""Operations shared by mocks and worksheets (sync; worker threads, course lock).

A set issues one attempt per item up front. Paper sets are committed by `finish` (empty
answers marked as paper, confidence per item, then reveal); browser mocks by `submit`
(autosaved drafts, confidence, reveal). Afterwards each item is self-graded against its
criteria and may get a photo for a model second opinion. Opening the solution sheet is
logged as `help_opened(solution)`: before the set is closed it makes every attempt assisted.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from fastapi import HTTPException

from lecturepilot.study.events import HelpOpened
from lecturepilot.study.items import Item
from lecturepilot.study_api import attempts as lifecycle
from lecturepilot.study_api.answers import StoredAnswer, Upload, store_images
from lecturepilot.study_api.attempt_meta import update_meta
from lecturepilot.study_api.attempt_views import load, machine_grade
from lecturepilot.study_api.store import StudyStore, now


class PaperSet(Protocol):
    course_id: str
    item_ids: list[str]
    attempts: dict[str, str]
    solutions_opened_before: object
    solutions_opened_after: object

    @property
    def closed(self) -> bool: ...


def issue_set(
    store: StudyStore,
    course_id: str,
    items: list[tuple[Item, str]],
    mode: str,
    **meta: str,
) -> dict[str, str]:
    """Issue one attempt per (item, variant); the items must have no open attempt."""
    attempts: dict[str, str] = {}
    for item, variant in items:
        attempt_id, _ = lifecycle.issue(store, course_id, item, mode, variant, **meta)
        attempts[item.id] = attempt_id
    return attempts


def attempt_of(record: PaperSet, item_id: str) -> str:
    attempt_id = record.attempts.get(item_id)
    if attempt_id is None:
        raise HTTPException(404, "This problem is not part of the set.")
    return attempt_id


def close_attempts(
    store: StudyStore,
    course_id: str,
    record: PaperSet,
    set_id: str,
    answers: dict[str, StoredAnswer],
    uploads: Callable[[StoredAnswer], list[Upload]],
    confidence: dict[str, int],
    *,
    paper: bool,
) -> None:
    """Commit (idempotent), rate and reveal every attempt of the set, in item order."""
    unknown = set(confidence) - set(record.item_ids)
    if unknown:
        raise HTTPException(422, "confidence must be keyed by item ids of this set.")
    for item_id in record.item_ids:
        attempt_id = record.attempts[item_id]
        answer = answers.get(item_id) or StoredAnswer()
        if not paper and answer.empty():
            answer = StoredAnswer(could_not_start=True)
        if paper:
            update_meta(
                store.paths(course_id), attempt_id, lambda m: setattr(m, "paper_set", set_id)
            )
        lifecycle.commit(store, course_id, attempt_id, answer, uploads(answer), validate=False)
        rating = confidence.get(item_id)
        data = load(store, course_id)
        record_ = data.record(attempt_id)
        if rating is not None and not record_.could_not_start and not record_.revealed:
            lifecycle.rate(store, course_id, attempt_id, rating)
        lifecycle.reveal(store, course_id, attempt_id)


def self_grade(
    store: StudyStore,
    course_id: str,
    record: PaperSet,
    item_id: str,
    criteria_met: list[str],
    points: float | None,
) -> str:
    if not record.closed:
        raise HTTPException(409, "Finish the set before grading it.")
    attempt_id = attempt_of(record, item_id)
    lifecycle.self_mark(store, course_id, attempt_id, criteria_met, points=points)
    return attempt_id


def add_photos(
    store: StudyStore, course_id: str, record: PaperSet, item_id: str, uploads: list[Upload]
) -> str:
    """Store handwritten-answer photos for one paper item; the caller requests the grade."""
    if not record.closed:
        raise HTTPException(409, "Finish the set before adding photos.")
    if not uploads:
        raise HTTPException(422, "Send at least one photo (images[]).")
    attempt_id = attempt_of(record, item_id)
    with store.lock(course_id):
        data = load(store, course_id)
        if machine_grade(data, attempt_id) is not None:
            raise HTTPException(409, "This answer already has a second opinion.")
        names = store_images(data.paths.answer_dir(attempt_id), uploads)

        def add(meta) -> None:
            meta.photos = list(dict.fromkeys([*meta.photos, *names]))
            meta.grade_job = None

        update_meta(data.paths, attempt_id, add)
    return attempt_id


def log_solutions(store: StudyStore, course_id: str, record: PaperSet) -> bool:
    """Log opening the solution sheet once per phase; returns whether the record changed."""
    before = not record.closed
    if (record.solutions_opened_before if before else record.solutions_opened_after) is not None:
        return False
    with store.lock(course_id):
        data = load(store, course_id)
        for item_id in record.item_ids:
            attempt_id = record.attempts[item_id]
            attempt = data.record(attempt_id)
            if (attempt.committed_at is None) != before:
                continue
            event = store.event(
                HelpOpened,
                course_id,
                data.item_of(attempt),
                level="solution",
                before_commit=before,
                attempt_id=attempt_id,
            )
            store.append(course_id, event)
    stamp = now()
    if before:
        record.solutions_opened_before = stamp
    else:
        record.solutions_opened_after = stamp
    return True
