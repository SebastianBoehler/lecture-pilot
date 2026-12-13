"""Mock exam lifecycle (sync; worker threads under the course lock). See `mock_store.py`.

Creation and closing are resumable (see `set_flow.py`): `recover` completes an unfinished
issue or close, and submits an expired browser mock on the server. Every read goes through
it, so no view ever shows a half-created or half-closed mock.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import HTTPException

from lecturepilot.study.items import Item
from lecturepilot.study_api.answers import (
    MAX_IMAGES,
    StoredAnswer,
    Upload,
    check_draft,
    committable,
    store_images,
)
from lecturepilot.study_api.attempt_views import load
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.mock_select import DEFAULT_MINUTES, sealed_papers, select_mock
from lecturepilot.study_api.mock_store import MockRecord, all_mocks, read_mock, write_mock
from lecturepilot.study_api.paths import require_image_name
from lecturepilot.study_api.plan_entries import course_plan
from lecturepilot.study_api.safe_files import read_bytes
from lecturepilot.study_api.set_flow import attempt_of, check_confidence, close_attempts, issue_set
from lecturepilot.study_api.set_models import CreateMock
from lecturepilot.study_api.store import StudyStore, new_id, now

RECENT_KEYS = 32


def _sealed_items(store: StudyStore, course_id: str, body: CreateMock, mocks: list[MockRecord]):
    """The next unwritten sealed paper, its path, and whether today is in its window."""
    papers = sealed_papers(store.require_snapshot(course_id))
    if not papers:
        raise HTTPException(409, "This course has no sealed past paper.")
    written = {m.paper for m in mocks if m.kind == "sealed"}
    left = [path for path in papers if path not in written]
    if not left:
        raise HTTPException(409, "You already wrote the sealed paper.")
    plan = course_plan(store, course_id, body.timezone)
    in_window = plan is not None and any(e.kind == "sealed_mock" for e in plan.entries)
    return papers[left[0]], left[0], in_window


def select(store: StudyStore, course_id: str, body: CreateMock, mocks: list[MockRecord], at):
    """Items, time limit, note, paper path and whether the sealed paper needs confirmation.
    Pure: shared by `create` and the side-effect-free preview."""
    if body.kind == "sealed":
        items, paper, in_window = _sealed_items(store, course_id, body, mocks)
        minutes = body.minutes or sum(i.est_minutes for i in items)
        note = f"The sealed paper: {len(items)} problems in page order"
        return items, minutes, note, paper, not in_window
    minutes = body.minutes or DEFAULT_MINUTES
    snapshot = store.require_snapshot(course_id)
    items, note = select_mock(
        snapshot, store.state(course_id), minutes, body.concept_ids, body.include_generated, at
    )
    return items, minutes, note, None, False


def _issue(store: StudyStore, course_id: str, record: MockRecord, items: list[Item]) -> None:
    mode = "sealed_mock" if record.kind == "sealed" else "mock"
    paper = {"paper_set": record.mock_id} if record.delivery == "paper" else {}
    picked = [(item, "standard") for item in items]
    issue_set(store, course_id, record, picked, mode, mock_id=record.mock_id, **paper)
    record.issuing = False
    write_mock(store.paths(course_id), record)


def create(store: StudyStore, course_id: str, body: CreateMock) -> tuple[MockRecord, bool]:
    with store.lock(course_id):
        paths = store.paths(course_id)
        mocks = all_mocks(paths, strict=True)
        current = next((m for m in mocks if not m.closed), None)
        if current is not None:
            return recover(store, course_id, current.mock_id), False
        at = now()
        items, minutes, note, paper, unconfirmed = select(store, course_id, body, mocks, at)
        if unconfirmed and not body.outside_window_ok:
            raise Conflict(
                "The sealed paper is reserved for the last days before the exam. Writing it now "
                "uses it up: confirm with outside_window_ok.",
                reason="outside_window",
            )
        if not items:
            raise HTTPException(409, "No problems are available for a mock exam yet.")
        started = None if body.delivery == "paper" and body.timed else at
        record = MockRecord(
            mock_id=new_id("m"),
            course_id=course_id,
            kind=body.kind,
            delivery=body.delivery,
            timed=body.timed,
            minutes=minutes,
            created_at=at,
            started_at=started,
            ends_at=started + timedelta(minutes=minutes) if started and body.timed else None,
            item_ids=[i.id for i in items],
            attempts={i.id: new_id("a") for i in items},
            issuing=True,
            concept_ids=sorted({c for i in items for c in i.concept_ids}),
            selection_note=note,
            paper=paper,
        )
        write_mock(paths, record)  # the reservation is durable before any attempt exists
        _issue(store, course_id, record, items)
        return record, True


def recover(store: StudyStore, course_id: str, mock_id: str) -> MockRecord:
    """Read a mock, completing an unfinished issue or close (an expired browser mock is
    submitted as it stands)."""
    with store.lock(course_id):
        record = read_mock(store.paths(course_id), mock_id)
        if record.issuing:
            _issue(store, course_id, record, [store.item(course_id, i) for i in record.item_ids])
        if not record.closed and record.closing_at is None:
            if record.delivery == "browser" and record.expired():
                _freeze(store, course_id, record, {})
        if not record.closed and record.closing_at is not None:
            _complete(store, course_id, record)
        return record


def start(store: StudyStore, course_id: str, mock_id: str) -> MockRecord:
    """Start a timed paper mock's clock (idempotent; other mocks start at creation)."""
    with store.lock(course_id):
        record = recover(store, course_id, mock_id)
        if record.started_at is None and not record.closed:
            record.started_at = now()
            record.ends_at = record.started_at + timedelta(minutes=record.minutes)
            write_mock(store.paths(course_id), record)
        return record


def save_draft(
    store: StudyStore,
    course_id: str,
    mock_id: str,
    item_id: str,
    draft: StoredAnswer,
    keep: list[str],
    uploads: list[Upload],
    key: str | None = None,
) -> StoredAnswer:
    """Save one item's draft. A retried key (`idempotency_key`) changes nothing, so a late
    retry of an older save never overwrites a newer one."""
    with store.lock(course_id):
        paths = store.paths(course_id)
        record = recover(store, course_id, mock_id)
        if record.delivery != "browser":
            raise HTTPException(409, "Paper mocks are answered on paper.")
        if record.closed:
            raise HTTPException(409, "This mock was already submitted.")
        attempt_id = attempt_of(record, item_id)
        seen = record.draft_keys.get(item_id, [])
        if key is not None and key in seen:
            return record.drafts.get(item_id) or StoredAnswer()
        attempt = load(store, course_id).record(attempt_id)
        check_draft(draft, store.item(course_id, item_id, attempt.item_revision), attempt_id,
                    attempt.variant)  # fmt: skip
        directory = paths.mock_images(mock_id)
        kept = [require_image_name(ref.rsplit("/", 1)[-1]) for ref in keep]
        if any(read_bytes(directory / name, paths.root) is None for name in kept):
            raise HTTPException(422, "keep_images names an image this mock does not hold.")
        if len(kept) + len(uploads) > MAX_IMAGES:
            raise HTTPException(413, f"At most {MAX_IMAGES} images per answer.")
        # One ref per kept ref and per uploaded file, in order (identical files share a blob).
        names = [*kept, *store_images(directory, uploads, paths.root)]
        record.drafts[item_id] = draft.model_copy(update={"images": names})
        if key is not None:
            record.draft_keys[item_id] = [*seen, key][-RECENT_KEYS:]
        write_mock(paths, record)
        return record.drafts[item_id]


def close(
    store: StudyStore, course_id: str, mock_id: str, confidence: dict[str, int], delivery: str
) -> MockRecord:
    """Submit (browser) or finish (paper): freeze, then commit, rate and reveal (idempotent;
    a retry completes an interrupted close with the frozen answers and ratings)."""
    with store.lock(course_id):
        record = recover(store, course_id, mock_id)
        if record.delivery != delivery:
            verb = "finished, not submitted" if record.delivery == "paper" else "submitted"
            raise HTTPException(409, f"{record.delivery.title()} mocks are {verb}.")
        if not record.closed:
            _freeze(store, course_id, record, confidence)
            _complete(store, course_id, record)
        return record


def _freeze(store: StudyStore, course_id: str, record: MockRecord, confidence: dict) -> None:
    check_confidence(record, confidence)
    if record.delivery == "browser":
        data = load(store, course_id)
        for item_id, attempt_id in record.attempts.items():
            attempt = data.record(attempt_id)
            draft = record.drafts.get(item_id) or StoredAnswer()
            item = data.item_of(attempt)
            record.drafts[item_id] = committable(draft, item, attempt_id, attempt.variant)
    record.closing_at = now()
    record.closing_confidence = dict(confidence)
    write_mock(store.paths(course_id), record)


def _complete(store: StudyStore, course_id: str, record: MockRecord) -> None:
    paths = store.paths(course_id)
    directory = paths.mock_images(record.mock_id)

    def uploads(answer: StoredAnswer) -> list[Upload]:
        found = [(n, read_bytes(directory / n, paths.root)) for n in answer.images]
        if any(data is None for _, data in found):
            raise HTTPException(500, "An image saved with this mock is missing.")
        return [Upload(n, data) for n, data in found if data is not None]

    paper = record.delivery == "paper"
    answers = {} if paper else record.drafts
    close_attempts(
        store, course_id, record, record.mock_id, answers, uploads, record.closing_confidence,
        paper=paper,
    )  # fmt: skip
    if paper:
        record.finished_at = now()
    else:
        record.submitted_at = now()
    write_mock(paths, record)
