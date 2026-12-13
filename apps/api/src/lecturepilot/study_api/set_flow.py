"""Operations shared by mocks and worksheets (sync; worker threads, course lock).

A set issues one attempt per item up front. Paper sets are committed by `finish` (empty
answers marked as paper, confidence per item, then reveal); browser mocks by `submit`
(autosaved drafts, confidence, reveal). Afterwards each item is self-graded against its
criteria and may get a photo for a model second opinion. The solution sheet opens only once
the set is finished (409 `finish_required` before), and opening it is logged as post-commit
`help_opened(solution)`.

Both ends of a set are resumable. Creation writes the set record with pre-assigned attempt
ids (`issuing`) before issuing them; closing writes `closing_at` with the frozen answers and
confidence before any commit. Every read completes an unfinished creation or closing, so a
crash never leaves attempts without their set or a set half closed. A paper item's photo is a
second opinion on its saved self-grade, never a replacement for it (409 `self_grade_required`).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from fastapi import HTTPException

from lecturepilot.study.events import HelpOpened
from lecturepilot.study.items import Item
from lecturepilot.study_api import attempts as lifecycle
from pathlib import Path

from lecturepilot.study_api.answers import (
    MAX_IMAGES,
    StoredAnswer,
    Upload,
    check_draft,
    committable,
    store_images,
)
from lecturepilot.study_api.attempt_meta import read_meta, update_meta
from lecturepilot.study_api.attempt_views import load, machine_grade
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.paths import require_image_name
from lecturepilot.study_api.safe_files import read_bytes
from lecturepilot.study_api.store import StudyStore, now

RECENT_KEYS = 32


class PaperSet(Protocol):
    course_id: str
    item_ids: list[str]
    attempts: dict[str, str]
    issuing: bool
    closing_at: object
    closing_confidence: dict[str, int]
    solutions_opened_before: object
    solutions_opened_after: object

    @property
    def closed(self) -> bool: ...


def issue_set(
    store: StudyStore,
    course_id: str,
    record: PaperSet,
    items: list[tuple[Item, str]],
    mode: str,
    entry_modes: dict[str, str] | None = None,
    **meta: str,
) -> None:
    """Issue the set's pre-assigned attempt per (item, variant), idempotently; `entry_modes`
    (item id -> plan entry mode) records what each item was planned as."""
    for item, variant in items:
        attempt_id = record.attempts[item.id]
        entry_mode = (entry_modes or {}).get(item.id)
        lifecycle.issue(
            store, course_id, item, mode, variant, attempt_id=attempt_id, entry_mode=entry_mode,
            **meta,
        )  # fmt: skip


class BrowserSet(PaperSet, Protocol):
    drafts: dict[str, StoredAnswer]
    draft_keys: dict[str, list[str]]


def store_draft(
    store: StudyStore,
    course_id: str,
    record: BrowserSet,
    item_id: str,
    draft: StoredAnswer,
    keep: list[str],
    uploads: list[Upload],
    key: str | None,
    directory: Path,
) -> StoredAnswer:
    """Put one item's draft on an open browser set (the caller holds the lock and persists).
    A retried key changes nothing, so a late retry of an older save never wins."""
    attempt_id = attempt_of(record, item_id)
    seen = record.draft_keys.get(item_id, [])
    if key is not None and key in seen:
        return record.drafts.get(item_id) or StoredAnswer()
    attempt = load(store, course_id).record(attempt_id)
    check_draft(draft, store.item(course_id, item_id, attempt.item_revision), attempt_id,
                attempt.variant)  # fmt: skip
    root = store.paths(course_id).root
    kept = [require_image_name(ref.rsplit("/", 1)[-1]) for ref in keep]
    if any(read_bytes(directory / name, root) is None for name in kept):
        raise HTTPException(422, "keep_images names an image this set does not hold.")
    if len(kept) + len(uploads) > MAX_IMAGES:
        raise HTTPException(413, f"At most {MAX_IMAGES} images per answer.")
    # One ref per kept ref and per uploaded file, in order (identical files share a blob).
    names = [*kept, *store_images(directory, uploads, root)]
    record.drafts[item_id] = draft.model_copy(update={"images": names})
    if key is not None:
        record.draft_keys[item_id] = [*seen, key][-RECENT_KEYS:]
    return record.drafts[item_id]


def freeze_drafts(store: StudyStore, course_id: str, record: BrowserSet) -> None:
    """Replace each draft by what of it is committed (an incomplete ordering is dropped)."""
    data = load(store, course_id)
    for item_id, attempt_id in record.attempts.items():
        attempt = data.record(attempt_id)
        draft = record.drafts.get(item_id) or StoredAnswer()
        item = data.item_of(attempt)
        record.drafts[item_id] = committable(draft, item, attempt_id, attempt.variant)


def stored_uploads(store: StudyStore, course_id: str, directory: Path):
    """The images of a frozen draft, read back from the set's image folder."""
    root = store.paths(course_id).root

    def uploads(answer: StoredAnswer) -> list[Upload]:
        found = [(n, read_bytes(directory / n, root)) for n in answer.images]
        if any(data is None for _, data in found):
            raise HTTPException(500, "An image saved with this set is missing.")
        return [Upload(n, data) for n, data in found if data is not None]

    return uploads


def check_confidence(record: PaperSet, confidence: dict[str, int]) -> None:
    if set(confidence) - set(record.item_ids):
        raise HTTPException(422, "confidence must be keyed by item ids of this set.")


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
    check_confidence(record, confidence)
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
        if data.record(attempt_id).self_marked is None:
            raise Conflict(
                "Mark your answer against the checklist first; the photo is a second opinion.",
                code="self_grade_required",
                attempt_id=attempt_id,
            )
        if machine_grade(data, attempt_id) is not None:
            raise HTTPException(409, "This answer already has a second opinion.")
        meta = read_meta(data.paths, attempt_id)
        if meta.grade_job is not None and meta.grade_job.status == "pending":
            raise Conflict(
                "Your photos are being graded; wait for the result before adding more.",
                code="grading_in_progress",
                attempt_id=attempt_id,
            )
        if len({*meta.photos, *(u.name for u in uploads)}) > MAX_IMAGES:
            raise HTTPException(413, f"At most {MAX_IMAGES} photos per answer.")
        names = store_images(data.paths.answer_dir(attempt_id), uploads, data.paths.root)

        def add(meta) -> None:
            meta.photos = list(dict.fromkeys([*meta.photos, *names]))
            meta.grade_job = None

        update_meta(data.paths, attempt_id, add)
    return attempt_id


def require_finished(record: PaperSet) -> None:
    """Solutions come after the work: the sheet opens only once the set is finished."""
    if not record.closed:
        raise Conflict(
            "Solutions open after you finish. Finish the set first.",
            code="finish_required",
        )


def log_solutions(store: StudyStore, course_id: str, record: PaperSet) -> bool:
    """Log opening the solution sheet of a finished set once; returns whether it changed."""
    require_finished(record)
    if record.solutions_opened_after is not None:
        return False
    with store.lock(course_id):
        data = load(store, course_id)
        for item_id in record.item_ids:
            attempt_id = record.attempts[item_id]
            attempt = data.record(attempt_id)
            if attempt.committed_at is None:
                continue
            event = store.event(
                HelpOpened,
                course_id,
                data.item_of(attempt),
                level="solution",
                before_commit=False,
                attempt_id=attempt_id,
            )
            store.append(course_id, event)
    record.solutions_opened_after = now()
    return True
