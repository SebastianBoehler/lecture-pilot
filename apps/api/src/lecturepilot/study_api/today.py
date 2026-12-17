"""Project the planner's `Plan` onto the `TodayView` wire shape. The plan is recomputed on
every request, so it refreshes between sessions without learner input."""

from __future__ import annotations

import hashlib
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from lecturepilot.study.plan_models import CoursePlan, PlanEntry, UncoveredTopic
from lecturepilot.study.workflow import review_pending
from lecturepilot.study_api.mock_store import MockRecord, all_mocks
from lecturepilot.study_api.plan_entries import attempted_today, entry_id, todays_plan
from lecturepilot.study_api.plan_text import entry_note, set_note
from lecturepilot.study_api.store import StudyStore, now
from lecturepilot.study_api.today_models import (
    CourseToday,
    DisplacedView,
    EntryView,
    MoreView,
    NextAction,
    TodayView,
)
from lecturepilot.study_api.today_next import next_action, risk_view, waiting
from lecturepilot.study_api.worksheet_store import WorksheetRecord, all_worksheets


class _Numbering:
    def __init__(self) -> None:
        self.n = 0

    def next(self) -> int:
        self.n += 1
        return self.n


def entry_view(
    entry: PlanEntry,
    course: CoursePlan,
    titles: dict[str, str],
    done: set[str],
    zone: ZoneInfo,
    issued: dict[str, datetime],
    numbering: _Numbering,
    check: tuple[int, int] = (1, 1),
) -> EntryView:
    number = numbering.next() if entry.hide_method_title else 0
    title = titles.get(entry.concept_ids[0], "") if entry.concept_ids else ""
    started_at = issued.get(entry.attempt_ids[0]) if entry.attempt_ids else None
    started = started_at.astimezone(zone).date().isoformat() if started_at else ""
    next_item = (
        entry.item_ids[0]
        if entry.kind == "resume"
        else next((i for i in entry.item_ids if i not in done), None)
    )
    return EntryView(
        entry_id=entry_id(entry, course.today),
        course_id=entry.course_id,
        kind=entry.kind,
        mode=entry.mode,
        text=entry_note(entry, number=number, title=title, started=started, check=check),
        reason=None if entry.hide_method_title else entry.reason,
        item_ids=list(entry.item_ids),
        item_id=next_item,
        concept_ids=list(entry.concept_ids),
        concept_id=entry.concept_ids[0] if entry.concept_ids else None,
        attempt_ids=list(entry.attempt_ids),
        attempt_id=entry.attempt_ids[0] if entry.attempt_ids else None,
        worked_example_item_id=entry.worked_example_item_id,
        est_minutes=entry.est_minutes,
        hide_method_title=entry.hide_method_title,
        variant=entry.variant,
        due_on=entry.due_on,
        overdue_days=entry.overdue_days,
        check_phase=entry.check_phase,
        mastery_step=entry.mastery_step,
        pulled_forward=entry.pulled_forward,
        stage=entry.stage,
    )


def set_entries(
    course_id: str, mocks: list[MockRecord], sheets: list[WorksheetRecord]
) -> list[EntryView]:
    """One resume entry per open mock or worksheet of the course (never one per item)."""
    views = []
    sets = [(m.kind, m.mock_id, None) for m in mocks if not m.closed]
    sets += [("worksheet", None, w.worksheet_id) for w in sheets if not w.closed]
    for kind, mock_id, worksheet_id in sets:
        key = mock_id or worksheet_id or ""
        views.append(
            EntryView(
                entry_id="p" + hashlib.sha256(f"{course_id}\0{key}".encode()).hexdigest()[:16],
                course_id=course_id,
                kind="resume",
                mode="worksheet"
                if worksheet_id
                else ("sealed_mock" if kind == "sealed" else "mock"),
                text=set_note(kind),
                item_ids=[],
                concept_ids=[],
                attempt_ids=[],
                est_minutes=0,
                hide_method_title=True,
                variant="standard",
                mock_id=mock_id,
                worksheet_id=worksheet_id,
            )
        )
    return views


def today_view(store: StudyStore, timezone: str | None) -> TodayView:
    at = now()
    plan_, inputs = todays_plan(store, timezone, at)
    zone = ZoneInfo(plan_.timezone)
    by_id = {c.course.id: c for c in inputs}
    rows = {a.course_id: a for a in plan_.allocations}
    worksheets = all_worksheets(store.layout, store.user_id)
    courses: list[CourseToday] = []
    for course in plan_.courses:
        data = by_id[course.course_id]
        views = CourseViews(store, course, data, zone)
        mocks = all_mocks(store.paths(course.course_id))
        sheets = [w for w in worksheets if w.course_id == course.course_id]
        awaiting = {
            a.mock_id
            for a in data.state.attempts
            if a.mock_id
            and (
                a.unverified_reason == "disputed"
                or review_pending(a, data.knowledge.item_revision(a.item_id, a.item_revision))
            )
        }
        entries = set_entries(course.course_id, mocks, sheets) + [
            views.of(e) for e in course.entries
        ]
        pending = [views.of(e) for e in course.pending]
        more = [views.of(e) for e in course.more]
        action = next_action(entries, pending, more)
        row = rows[course.course_id]
        courses.append(
            CourseToday(
                course_id=course.course_id,
                title=data.course.title,
                exam_date=data.course.exam_date,
                ready=True,
                days_remaining=course.days_remaining,
                status=course.status,
                phase=course.phase,
                time_available=row.minutes,
                time_basis=row.basis,
                minutes=course.minutes,
                planned_minutes=course.planned_minutes,
                spent_today_minutes=course.spent_today_minutes,
                mixed_share=course.mixed_share,
                next_action=action,
                waiting=None if action else waiting(course, at, zone),
                entries=entries,
                more_available=len(more),
                pending=pending,
                displaced=[
                    DisplacedView(entry=views.of(d.entry), reason=d.reason)
                    for d in course.displaced
                ],
                uncovered=_fractions(course.uncovered_topics, data.knowledge.concepts),
                needs_another_problem=course.needs_another_problem,
                messages=course.messages,
                reentry=course.reentry,
                deadline_risk=risk_view(course.deadline_risk, course.course_id, row.minutes),
                open_worksheet_id=next((w.worksheet_id for w in sheets if not w.closed), None),
                review_mock_ids=[m.mock_id for m in mocks if m.closed and m.mock_id in awaiting],
            )
        )
    courses += unbuilt_courses(store, {c.course_id for c in courses})
    return TodayView(
        date=at.astimezone(zone).date(),
        generated_at=plan_.generated_at,
        timezone=plan_.timezone,
        total_minutes=sum(c.planned_minutes for c in courses),
        courses=courses,
    )


def more_view(
    store: StudyStore, course_id: str | None, minutes: int, timezone: str | None
) -> MoreView:
    """Keep going: the next entries beyond today's minutes, about `minutes` of them (always at
    least one while any is offered). Reading them changes nothing."""
    at = now()
    plan_, inputs = todays_plan(store, timezone, at)
    if course_id is not None and all(c.course_id != course_id for c in plan_.courses):
        raise HTTPException(404, "Course not found or not built yet.")
    zone = ZoneInfo(plan_.timezone)
    by_id = {c.course.id: c for c in inputs}
    picked: list[EntryView] = []
    left = 0
    for course in plan_.courses:
        if course_id is not None and course.course_id != course_id:
            continue
        views = CourseViews(store, course, by_id[course.course_id], zone)
        for entry in [*course.entries, *course.pending]:
            views.of(entry)  # numbering continues after today's entries
        for entry in course.more:
            view = views.of(entry)
            if not picked or sum(e.est_minutes for e in picked) + view.est_minutes <= minutes:
                picked.append(view)
            else:
                left += 1
    return MoreView(entries=picked, available=left)


class CourseViews:
    """Entry views of one course, numbered in order (hidden entries: "Mixed problem n")."""

    def __init__(self, store: StudyStore, course: CoursePlan, data, zone: ZoneInfo) -> None:
        self.course, self.zone = course, zone
        self.titles = {c.id: c.title for c in data.knowledge.concepts}
        self.done = attempted_today([data], course.course_id, course.today, zone)
        self.issued = {a.attempt_id: a.issued_at for a in data.state.attempts if a.issued_at}
        self.numbering = _Numbering()
        self.seen: dict[str, EntryView] = {}  # an entry listed twice keeps its number
        # Placement checks are numbered in delivery order after the ones already started.
        started = sum(1 for a in data.state.attempts if a.plan_mode == "placement")
        listed = [*course.entries, *course.pending, *course.more]
        keys = [entry_id(e, course.today) for e in listed if e.kind == "placement"]
        order = list(dict.fromkeys(keys))
        self.checks = {k: (started + n, started + len(order)) for n, k in enumerate(order, 1)}

    def of(self, entry: PlanEntry) -> EntryView:
        key = entry_id(entry, self.course.today)
        if key not in self.seen:
            self.seen[key] = entry_view(
                entry,
                self.course,
                self.titles,
                self.done,
                self.zone,
                self.issued,
                self.numbering,
                self.checks.get(key, (1, 1)),
            )
        return self.seen[key]


def unbuilt_courses(store: StudyStore, planned: set[str]) -> list[CourseToday]:
    """Courses without a knowledge base yet: their next action is building it."""
    out = []
    for course_id in store.course_ids():
        if course_id in planned:
            continue
        try:
            record = store.course(course_id)
        except HTTPException:  # unreadable courses are reported by /courses
            continue
        out.append(
            CourseToday(
                course_id=course_id,
                title=record.title,
                exam_date=record.exam_date,
                ready=False,
                next_action=NextAction(kind="setup", setup="build_knowledge"),
            )
        )
    return out


def _fractions(topics: list[UncoveredTopic], concepts) -> list[UncoveredTopic]:
    """Exam weights on the wire are fractions of the course total, as on Concepts."""
    total = sum(c.exam_weight for c in concepts)
    return [
        t.model_copy(update={"exam_weight": t.exam_weight / total if total else 0.0})
        for t in topics
    ]
