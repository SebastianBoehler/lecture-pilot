"""Today's plan for the learner: planner input from every course, entry ids, the wire view and
the resolution of an entry into the item to issue.

`entry_id` is a hash of course, kind, mode, sorted item ids (concept ids for item-less
entries) and the local plan date, so it is stable for the day and names no method.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from lecturepilot.study.items import Item, SealedItemError
from lecturepilot.study.plan_models import CoursePlan, CoursePlanInput, Plan, PlanEntry
from lecturepilot.study.plan_models import StudyBudget
from lecturepilot.study.planner import plan
from lecturepilot.study.replay import replay
from lecturepilot.study_api.attempts import LEARNER_MODES
from lecturepilot.study_api.settings import read_settings, valid_timezone
from lecturepilot.study_api.store import StudyStore, now


def entry_id(entry: PlanEntry, day: date) -> str:
    key = [entry.course_id, entry.kind, entry.mode, sorted(entry.item_ids), day.isoformat()]
    if not entry.item_ids:
        key.append(sorted(entry.concept_ids))
    return "p" + hashlib.sha256(json.dumps(key).encode()).hexdigest()[:16]


def plan_inputs(store: StudyStore, at: datetime, course_ids: list[str] | None = None):
    inputs: list[CoursePlanInput] = []
    for course_id in course_ids if course_ids is not None else store.course_ids():
        try:
            snapshot = store.snapshot(course_id)
            course = store.study_course(course_id)
        except HTTPException:
            continue
        if snapshot is None:
            continue
        state = replay(store.published_events(course_id), snapshot, at, store.timezone())
        inputs.append(CoursePlanInput(course=course, knowledge=snapshot, state=state))
    return inputs


def todays_plan(
    store: StudyStore, timezone: str | None = None, at: datetime | None = None
) -> tuple[Plan, list[CoursePlanInput]]:
    """One authoritative zone: the settings timezone decides study days and eligibility. A
    request's `timezone` is only validated (an unknown name is a 422); a device in another
    zone changes the settings, never one read."""
    settings = read_settings(store.layout)
    if timezone:
        valid_timezone(timezone)
    zone = settings.timezone
    at = at or now()
    inputs = plan_inputs(store, at)
    budget = StudyBudget(default_minutes=settings.daily_minutes, timezone=zone)
    return plan(inputs, at, budget), inputs


def course_plan(
    store: StudyStore, course_id: str, timezone: str | None = None
) -> CoursePlan | None:
    """This course's share of today's plan, computed exactly as `GET /study/today` computes it
    (in the settings timezone), or None
    before the first build. An invalid timezone is a 422."""
    try:
        plan_, _ = todays_plan(store, timezone)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return next((c for c in plan_.courses if c.course_id == course_id), None)


def attempted_today(store_inputs: list[CoursePlanInput], course_id: str, day: date, zone) -> set:
    data = next((c for c in store_inputs if c.course.id == course_id), None)
    if data is None:
        return set()
    return {
        a.item_id
        for a in data.state.attempts
        if a.issued_at is not None and a.issued_at.astimezone(zone).date() == day
    }


def find_entry(plan_: Plan, wanted: str) -> PlanEntry | None:
    for course in plan_.courses:
        day = course.today
        for entry in [*course.entries, *course.pending, *course.more]:
            if entry_id(entry, day) == wanted:
                return entry
    return None


def resolve_start(
    store: StudyStore,
    course_id: str,
    item_id: str | None,
    mode: str | None,
    wanted_entry: str | None,
    timezone: str | None = None,
) -> tuple[Item, str, str, str | None]:
    """(item, mode, variant, entry id) for `POST /attempts`. A resume entry resolves to its
    open attempt's item (issuing returns that attempt)."""
    variant = "standard"
    resume = False
    if wanted_entry is not None:
        try:
            plan_, inputs = todays_plan(store, timezone)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        entry = find_entry(plan_, wanted_entry)
        if entry is None or entry.course_id != course_id:
            raise HTTPException(409, "This plan entry is no longer current; reload today's plan.")
        resume = entry.kind == "resume"
        if not resume and entry.mode not in LEARNER_MODES:
            raise HTTPException(409, "Start this entry from its own page (lesson or mock).")
        if item_id is not None and item_id not in entry.item_ids:
            raise HTTPException(422, "The item is not part of this plan entry.")
        if item_id is None and resume:
            item_id = entry.item_ids[0]
        elif item_id is None:
            course = plan_.course(course_id)
            done = attempted_today(inputs, course_id, course.today, ZoneInfo(plan_.timezone))
            item_id = next((i for i in entry.item_ids if i not in done), None)
            if item_id is None:
                raise HTTPException(409, "Every item of this entry was already attempted today.")
        mode, variant = entry.mode or "new", entry.variant
    if item_id is None:
        raise HTTPException(422, "Send item_id or entry_id.")
    if mode == "placement" and wanted_entry is None:  # the plan bounds placement at issue
        raise HTTPException(409, "Placement checks start from today's plan (send entry_id).")
    mode = mode or "new"
    if not resume and mode not in LEARNER_MODES:
        raise HTTPException(422, f"Mode {mode} is not issued from this route.")
    try:
        item = store.item(course_id, item_id)
        if not (resume and mode == "sealed_mock"):
            item.public_view()
    except SealedItemError as error:
        raise HTTPException(404, "Item not found.") from error
    return item, mode, variant, wanted_entry
