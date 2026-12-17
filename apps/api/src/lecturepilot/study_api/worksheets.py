"""Worksheet creation, drafts and closing (sync; worker threads). See `worksheet_store.py`.

A worksheet prints today's planned problems of one course: one `worksheet`-mode attempt per
problem not yet attempted today and not open elsewhere (resume entries stay in the
browser), with each learn entry's worked example printed first and logged as studied.
A paper worksheet is finished (answers on paper); a browser worksheet keeps autosaved drafts
and is submitted with them. Creation and closing are resumable (`set_flow.py`): `recover` completes either.
"""

from __future__ import annotations

from zoneinfo import ZoneInfo

from fastapi import HTTPException

from lecturepilot.study.events import HelpOpened
from lecturepilot.study.plan_models import Plan
from lecturepilot.study_api.attempts import LEARNER_MODES
from lecturepilot.study_api.plan_entries import attempted_today, entry_id, plan_inputs, todays_plan
from lecturepilot.study_api.answers import StoredAnswer, Upload
from lecturepilot.study_api.set_flow import (
    check_confidence,
    close_attempts,
    freeze_drafts,
    issue_set,
    store_draft,
    stored_uploads,
)
from lecturepilot.study_api.set_models import CreateWorksheet
from lecturepilot.study_api.store import StudyStore, new_id, now
from lecturepilot.study_api.worksheet_store import (
    WorksheetRecord,
    all_worksheets,
    read_worksheet,
    write_worksheet,
)

PRINTABLE_MODES = LEARNER_MODES - {"lesson"}


def _course(plan_, wanted: str | None):
    for course in plan_.courses:
        if wanted is not None and course.course_id != wanted:
            continue
        if any(e.kind != "resume" and e.item_ids for e in course.entries):
            return course
    if wanted is not None:
        raise HTTPException(409, "Nothing from today's plan of this course can be printed.")
    raise HTTPException(409, "Nothing from today's plan can be printed.")


def _existing(store: StudyStore, plan_: Plan, wanted: str | None) -> WorksheetRecord | None:
    """Today's open worksheet (of the requested course), found before the plan is checked."""
    today = {c.course_id: c.today for c in plan_.courses}
    for sheet in all_worksheets(store.layout, store.user_id):
        if sheet.closed or (wanted is not None and sheet.course_id != wanted):
            continue
        if today.get(sheet.course_id) == sheet.plan_date:
            return sheet
    return None


def create(store: StudyStore, body: CreateWorksheet) -> tuple[WorksheetRecord, bool]:
    try:
        plan_, inputs = todays_plan(store, body.timezone)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    existing = _existing(store, plan_, body.course_id)
    if existing is not None:
        return recover(store, existing.worksheet_id), False
    course = _course(plan_, body.course_id)
    course_id, day = course.course_id, course.today
    with store.lock(course_id):
        if (existing := _existing(store, plan_, course_id)) is not None:
            return recover(store, existing.worksheet_id), False
        entries = [
            e
            for e in course.entries
            if e.kind != "resume" and e.mode in PRINTABLE_MODES and e.item_ids
        ]
        if body.entry_ids is not None:
            wanted = set(body.entry_ids)
            entries = [e for e in entries if entry_id(e, day) in wanted]
            if len(entries) != len(wanted):
                raise HTTPException(409, "Some entries are no longer current; reload the plan.")
        # Another tab may have opened a planned item before we acquired the lock.
        planned = next(c for c in inputs if c.course.id == course_id)
        current = plan_inputs(store, now(), [course_id])
        if not current or current[0].knowledge.revision != planned.knowledge.revision:
            raise HTTPException(409, "The course changed; reload the plan.")
        data = current[0]
        busy = attempted_today(current, course_id, day, ZoneInfo(plan_.timezone))
        busy.update(a.item_id for a in data.state.open_attempts())
        busy.update(i.id for i in data.knowledge.items if data.state.is_flagged(i.id, i.revision))
        picked, examples, chosen, modes = [], [], set(), {}
        for entry in entries:
            for item_id in entry.item_ids:
                item = data.knowledge.item(item_id)
                if item is None or item_id in busy or item_id in chosen:
                    continue
                picked.append((item, entry.variant))
                chosen.add(item_id)
                if entry.mode:
                    modes[item_id] = entry.mode
            example = entry.worked_example_item_id
            if example and example not in busy and example not in examples:
                examples.append(example)
        if not picked:
            raise HTTPException(409, "Everything planned today was already attempted.")
        record = WorksheetRecord(
            worksheet_id=new_id("w"),
            course_id=course_id,
            plan_date=day,
            timezone=plan_.timezone,
            created_at=now(),
            item_ids=[item.id for item, _ in picked],
            attempts={item.id: new_id("a") for item, _ in picked},
            variants={item.id: variant for item, variant in picked},
            entry_modes=modes,
            issuing=True,
            entry_ids=[entry_id(e, day) for e in entries],
            worked_example_ids=examples,
            delivery=body.delivery,
        )
        write_worksheet(store.layout, store.user_id, record)  # durable before any attempt
        _issue(store, record)
        return record, True


def _issue(store: StudyStore, record: WorksheetRecord) -> None:
    course_id, worksheet_id = record.course_id, record.worksheet_id
    picked = [
        (store.item(course_id, i), record.variants.get(i, "standard")) for i in record.item_ids
    ]
    ids = {"worksheet_id": worksheet_id}
    if record.delivery == "paper":
        ids["paper_set"] = worksheet_id
    issue_set(store, course_id, record, picked, "worksheet", record.entry_modes, **ids)
    exposed = store.state(course_id).exposed_items if record.worked_example_ids else {}
    for example in record.worked_example_ids:
        if example not in exposed:
            item = store.item(course_id, example)
            event = store.event(HelpOpened, course_id, item, level="solution", before_commit=False)
            store.append(course_id, event)
    record.issuing = False
    write_worksheet(store.layout, store.user_id, record)


def recover(store: StudyStore, worksheet_id: str) -> WorksheetRecord:
    """Read a worksheet, completing an interrupted creation or finish."""
    record = read_worksheet(store.layout, store.user_id, worksheet_id)
    if not (record.issuing or (record.closing_at is not None and not record.closed)):
        return record
    with store.lock(record.course_id):
        record = read_worksheet(store.layout, store.user_id, worksheet_id)
        if record.issuing:
            _issue(store, record)
        if record.closing_at is not None and not record.closed:
            _complete(store, record)
        return record


def save_draft(
    store: StudyStore,
    worksheet_id: str,
    item_id: str,
    draft: StoredAnswer,
    keep: list[str],
    uploads: list[Upload],
    key: str | None = None,
) -> StoredAnswer:
    """Autosave one answer of an open browser worksheet (a retried key changes nothing)."""
    record = recover(store, worksheet_id)
    with store.lock(record.course_id):
        record = recover(store, worksheet_id)
        if record.delivery != "browser":
            raise HTTPException(409, "This worksheet is answered on paper.")
        if record.closed:
            raise HTTPException(409, "This worksheet was already handed in.")
        directory = store.paths(record.course_id).worksheet_images(worksheet_id)
        saved = store_draft(
            store, record.course_id, record, item_id, draft, keep, uploads, key, directory
        )
        write_worksheet(store.layout, store.user_id, record)
        return saved


def finish(
    store: StudyStore, worksheet_id: str, confidence: dict[str, int], delivery: str = "paper"
) -> WorksheetRecord:
    """Finish (paper) or submit (browser): freeze, then commit, rate and reveal (idempotent;
    a retry completes an interrupted close with the frozen answers and ratings)."""
    record = recover(store, worksheet_id)
    with store.lock(record.course_id):
        record = recover(store, worksheet_id)
        if record.delivery != delivery:
            verb = "finished" if record.delivery == "paper" else "submitted"
            raise HTTPException(409, f"This worksheet is {verb}, not {_VERB[delivery]}.")
        if record.closed:
            return record
        check_confidence(record, confidence)
        if delivery == "browser":
            freeze_drafts(store, record.course_id, record)
        record.closing_at = now()
        record.closing_confidence = dict(confidence)
        write_worksheet(store.layout, store.user_id, record)  # ratings frozen first
        _complete(store, record)
        return record


_VERB = {"paper": "finished", "browser": "submitted"}


def _complete(store: StudyStore, record: WorksheetRecord) -> None:
    paper = record.delivery == "paper"
    directory = store.paths(record.course_id).worksheet_images(record.worksheet_id)
    close_attempts(
        store, record.course_id, record, record.worksheet_id,
        {} if paper else record.drafts, stored_uploads(store, record.course_id, directory),
        record.closing_confidence, paper=paper,
    )  # fmt: skip
    record.finished_at = now()
    write_worksheet(store.layout, store.user_id, record)
