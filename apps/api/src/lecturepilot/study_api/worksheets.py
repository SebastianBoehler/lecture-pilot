"""Worksheet creation and closing (sync; worker threads). See `worksheet_store.py`.

A worksheet prints today's planned problems of one course: one `worksheet`-mode attempt per
problem not yet attempted today and not open elsewhere (resume entries stay in the
browser), with each learn entry's worked example printed first and logged as studied.
"""

from __future__ import annotations

from zoneinfo import ZoneInfo

from fastapi import HTTPException

from lecturepilot.study.events import HelpOpened
from lecturepilot.study_api.attempts import LEARNER_MODES
from lecturepilot.study_api.plan_entries import attempted_today, entry_id, todays_plan
from lecturepilot.study_api.set_flow import close_attempts, issue_set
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


def create(store: StudyStore, body: CreateWorksheet) -> tuple[WorksheetRecord, bool]:
    try:
        plan_, inputs = todays_plan(store, body.timezone)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    course = _course(plan_, body.course_id)
    course_id, day = course.course_id, course.today
    with store.lock(course_id):
        for sheet in all_worksheets(store.layout, store.user_id):
            if sheet.course_id == course_id and sheet.plan_date == day and not sheet.closed:
                return sheet, False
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
        done = attempted_today(inputs, course_id, day, ZoneInfo(plan_.timezone))
        data = next(c for c in inputs if c.course.id == course_id)
        busy = done | {a.item_id for a in data.state.open_attempts()}
        picked, examples, chosen = [], [], set()
        for entry in entries:
            for item_id in entry.item_ids:
                item = data.knowledge.item(item_id)
                if item is None or item_id in busy or item_id in chosen:
                    continue
                picked.append((item, entry.variant))
                chosen.add(item_id)
            example = entry.worked_example_item_id
            if example and example not in busy and example not in examples:
                examples.append(example)
        if not picked:
            raise HTTPException(409, "Everything planned today was already attempted.")
        worksheet_id = new_id("w")
        attempts = issue_set(store, course_id, picked, "worksheet", worksheet_id=worksheet_id)
        for example in examples:
            item = data.knowledge.item(example)
            store.append(
                course_id,
                store.event(HelpOpened, course_id, item, level="solution", before_commit=False),
            )
        record = WorksheetRecord(
            worksheet_id=worksheet_id,
            course_id=course_id,
            plan_date=day,
            timezone=plan_.timezone,
            created_at=now(),
            item_ids=[item.id for item, _ in picked],
            attempts=attempts,
            entry_ids=[entry_id(e, day) for e in entries],
            worked_example_ids=examples,
        )
        write_worksheet(store.layout, store.user_id, record)
        return record, True


def finish(store: StudyStore, worksheet_id: str, confidence: dict[str, int]) -> WorksheetRecord:
    record = read_worksheet(store.layout, store.user_id, worksheet_id)
    with store.lock(record.course_id):
        record = read_worksheet(store.layout, store.user_id, worksheet_id)
        if record.finished_at is not None:
            return record
        close_attempts(
            store, record.course_id, record, worksheet_id, {}, lambda _: [], confidence, paper=True
        )
        record.finished_at = now()
        write_worksheet(store.layout, store.user_id, record)
        return record
