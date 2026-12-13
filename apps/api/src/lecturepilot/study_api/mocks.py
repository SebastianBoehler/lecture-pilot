"""Mock exam lifecycle (sync; worker threads under the course lock). See `mock_store.py`."""

from __future__ import annotations

from datetime import timedelta

from fastapi import HTTPException

from lecturepilot.study_api.answers import MAX_IMAGES, StoredAnswer, Upload, store_images
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.mock_select import DEFAULT_MINUTES, sealed_papers, select_mock
from lecturepilot.study_api.mock_store import MockRecord, all_mocks, read_mock, write_mock
from lecturepilot.study_api.paths import require_image_name
from lecturepilot.study_api.plan_entries import course_plan
from lecturepilot.study_api.set_flow import attempt_of, close_attempts, issue_set
from lecturepilot.study_api.set_models import CreateMock
from lecturepilot.study_api.store import StudyStore, new_id, now


def _sealed_items(store: StudyStore, course_id: str, body: CreateMock, mocks: list[MockRecord]):
    papers = sealed_papers(store.require_snapshot(course_id))
    if not papers:
        raise HTTPException(409, "This course has no sealed past paper.")
    written = {m.paper for m in mocks if m.kind == "sealed"}
    left = [path for path in papers if path not in written]
    if not left:
        raise HTTPException(409, "You already wrote the sealed paper.")
    plan = course_plan(store, course_id)
    in_window = plan is not None and any(e.kind == "sealed_mock" for e in plan.entries)
    if not in_window and not body.outside_window_ok:
        raise Conflict(
            "The sealed paper is reserved for the last days before the exam. Writing it now "
            "uses it up: confirm with outside_window_ok.",
            reason="outside_window",
        )
    return papers[left[0]], left[0]


def create(store: StudyStore, course_id: str, body: CreateMock) -> tuple[MockRecord, bool]:
    with store.lock(course_id):
        paths = store.paths(course_id)
        mocks = all_mocks(paths)
        current = next((m for m in mocks if not m.closed), None)
        if current is not None:
            return current, False
        at = now()
        paper = None
        if body.kind == "sealed":
            items, paper = _sealed_items(store, course_id, body, mocks)
            minutes = body.minutes or sum(i.est_minutes for i in items)
            note, mode = f"The sealed paper: {len(items)} problems in page order", "sealed_mock"
        else:
            minutes = body.minutes or DEFAULT_MINUTES
            snapshot = store.require_snapshot(course_id)
            items, note = select_mock(
                snapshot, store.state(course_id), minutes, body.concept_ids,
                body.include_generated, at,
            )  # fmt: skip
            mode = "mock"
        if not items:
            raise HTTPException(409, "No problems are available for a mock exam yet.")
        mock_id = new_id("m")
        attempts = issue_set(
            store, course_id, [(i, "standard") for i in items], mode, mock_id=mock_id
        )
        started = None if body.delivery == "paper" and body.timed else at
        record = MockRecord(
            mock_id=mock_id,
            course_id=course_id,
            kind=body.kind,
            delivery=body.delivery,
            timed=body.timed,
            minutes=minutes,
            created_at=at,
            started_at=started,
            ends_at=started + timedelta(minutes=minutes) if started and body.timed else None,
            item_ids=[i.id for i in items],
            attempts=attempts,
            concept_ids=sorted({c for i in items for c in i.concept_ids}),
            selection_note=note,
            paper=paper,
        )
        write_mock(paths, record)
        return record, True


def start(store: StudyStore, course_id: str, mock_id: str) -> MockRecord:
    """Start a timed paper mock's clock (idempotent; other mocks start at creation)."""
    with store.lock(course_id):
        record = read_mock(store.paths(course_id), mock_id)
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
) -> StoredAnswer:
    with store.lock(course_id):
        paths = store.paths(course_id)
        record = read_mock(paths, mock_id)
        if record.delivery != "browser":
            raise HTTPException(409, "Paper mocks are answered on paper.")
        if record.closed:
            raise HTTPException(409, "This mock was already submitted.")
        if record.expired():
            raise HTTPException(409, "Time is up: the mock is being submitted.")
        attempt_of(record, item_id)
        directory = paths.mock_images(mock_id)
        kept = [require_image_name(ref.rsplit("/", 1)[-1]) for ref in keep]
        if any(not (directory / name).is_file() for name in kept):
            raise HTTPException(422, "keep_images names an image this mock does not hold.")
        # One ref per kept ref and per uploaded file, in order (identical files share a blob).
        names = [*kept, *store_images(directory, uploads)]
        if len(names) > MAX_IMAGES:
            raise HTTPException(413, f"At most {MAX_IMAGES} images per answer.")
        record.drafts[item_id] = draft.model_copy(update={"images": names})
        write_mock(paths, record)
        return record.drafts[item_id]


def submit(
    store: StudyStore, course_id: str, mock_id: str, confidence: dict[str, int]
) -> MockRecord:
    """Commit, rate and reveal every browser answer (idempotent)."""
    with store.lock(course_id):
        paths = store.paths(course_id)
        record = read_mock(paths, mock_id)
        if record.delivery != "browser":
            raise HTTPException(409, "Paper mocks are finished, not submitted.")
        if record.submitted_at is not None:
            return record
        directory = paths.mock_images(mock_id)

        def uploads(answer: StoredAnswer) -> list[Upload]:
            return [Upload(n, (directory / n).read_bytes()) for n in answer.images]

        close_attempts(
            store, course_id, record, mock_id, record.drafts, uploads, confidence, paper=False
        )
        record.submitted_at = now()
        write_mock(paths, record)
        return record


def finish(
    store: StudyStore, course_id: str, mock_id: str, confidence: dict[str, int]
) -> MockRecord:
    """The learner put the pen down: commit and reveal every paper item (idempotent)."""
    with store.lock(course_id):
        paths = store.paths(course_id)
        record = read_mock(paths, mock_id)
        if record.delivery != "paper":
            raise HTTPException(409, "Browser mocks are submitted, not finished.")
        if record.finished_at is not None:
            return record
        close_attempts(store, course_id, record, mock_id, {}, lambda _: [], confidence, paper=True)
        record.finished_at = now()
        write_mock(paths, record)
        return record


def settle(store: StudyStore, course_id: str, record: MockRecord) -> tuple[MockRecord, bool]:
    """Submit an expired browser mock on the server (the client may be gone)."""
    if record.delivery == "browser" and not record.closed and record.expired():
        return submit(store, course_id, record.mock_id, {}), True
    return record, False
