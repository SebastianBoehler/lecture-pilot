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
    StoredAnswer,
    Upload,
)
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.mock_select import DEFAULT_MINUTES, sealed_papers, select_mock
from lecturepilot.study_api.mock_store import MockRecord, all_mocks, read_mock, write_mock
from lecturepilot.study_api.plan_entries import course_plan, entry_id
from lecturepilot.study_api.set_flow import (
    check_confidence,
    close_attempts,
    freeze_drafts,
    issue_set,
    store_draft,
    stored_uploads,
)
from lecturepilot.study_api.set_models import CreateMock
from lecturepilot.study_api.store import StudyStore, new_id, now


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


def _planned_items(store: StudyStore, course_id: str, body: CreateMock):
    """Today's planned exam: the plan's own items and their working time, as the plan has it
    now (a stale entry id is a 409)."""
    plan = course_plan(store, course_id, body.timezone)
    entry = (
        next(
            (
                e
                for e in [*plan.entries, *plan.more]
                if e.kind == "mock" and entry_id(e, plan.today) == body.entry_id
            ),
            None,
        )
        if plan is not None
        else None
    )
    if entry is None:
        raise Conflict("This exam is no longer in today's plan.", reason="entry_gone")
    items = [store.item(course_id, i) for i in entry.item_ids]
    note = f"Today's planned exam: {len(items)} problems"
    return items, sum(i.est_minutes for i in items), note


def select(store: StudyStore, course_id: str, body: CreateMock, mocks: list[MockRecord], at):
    """Items, time limit, note, paper path and whether the sealed paper needs confirmation.
    Pure: shared by `create` and the side-effect-free preview."""
    if body.kind == "sealed":
        items, paper, in_window = _sealed_items(store, course_id, body, mocks)
        minutes = body.minutes or sum(i.est_minutes for i in items)
        note = f"The sealed paper: {len(items)} problems in page order"
        return items, minutes, note, paper, not in_window
    if body.entry_id is not None:
        return (*_planned_items(store, course_id, body), None, False)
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
        directory = paths.mock_images(mock_id)
        saved = store_draft(store, course_id, record, item_id, draft, keep, uploads, key, directory)
        write_mock(paths, record)
        return saved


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
        freeze_drafts(store, course_id, record)
    record.closing_at = now()
    record.closing_confidence = dict(confidence)
    write_mock(store.paths(course_id), record)


def _complete(store: StudyStore, course_id: str, record: MockRecord) -> None:
    paths = store.paths(course_id)
    uploads = stored_uploads(store, course_id, paths.mock_images(record.mock_id))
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
