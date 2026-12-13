"""Project the planner's `Plan` onto the `TodayView` wire shape."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from lecturepilot.study.plan_models import CoursePlan, PlanEntry
from lecturepilot.study_api.plan_entries import attempted_today, entry_id, todays_plan
from lecturepilot.study_api.plan_text import displaced_reason, entry_text, locale_of
from lecturepilot.study_api.store import StudyStore, now
from lecturepilot.study_api.today_models import CourseToday, DisplacedView, EntryView, TodayView


class _Numbering:
    def __init__(self) -> None:
        self.n = 0

    def next(self) -> int:
        self.n += 1
        return self.n


def entry_view(
    entry: PlanEntry,
    course: CoursePlan,
    locale: str,
    titles: dict[str, str],
    done: set[str],
    zone: ZoneInfo,
    issued: dict[str, datetime],
    numbering: _Numbering,
) -> EntryView:
    number = numbering.next() if entry.hide_method_title else 0
    title = titles.get(entry.concept_ids[0], "") if entry.concept_ids else ""
    started_at = issued.get(entry.attempt_ids[0]) if entry.attempt_ids else None
    started = started_at.astimezone(zone).date().isoformat() if started_at else ""
    label, public = entry_text(entry, locale, number=number, title=title, started=started)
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
        label=label,
        public_reason=public,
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
    )


def today_view(store: StudyStore, timezone: str | None, locale: str | None) -> TodayView:
    at = now()
    plan_, inputs = todays_plan(store, timezone, at)
    zone = ZoneInfo(plan_.timezone)
    lang = locale_of(locale)
    by_id = {c.course.id: c for c in inputs}
    courses: list[CourseToday] = []
    for course in plan_.courses:
        data = by_id[course.course_id]
        titles = {c.id: c.title for c in data.knowledge.concepts}
        done = attempted_today(inputs, course.course_id, course.today, zone)
        issued = {a.attempt_id: a.issued_at for a in data.state.attempts if a.issued_at}
        numbering = _Numbering()

        def view(entry: PlanEntry) -> EntryView:
            return entry_view(entry, course, lang, titles, done, zone, issued, numbering)

        courses.append(
            CourseToday(
                course_id=course.course_id,
                title=data.course.title,
                exam_date=data.course.exam_date,
                ready=True,
                days_remaining=course.days_remaining,
                status=course.status,
                phase=course.phase,
                minutes=course.minutes,
                planned_minutes=course.planned_minutes,
                spent_today_minutes=course.spent_today_minutes,
                mixed_share=course.mixed_share,
                entries=[view(e) for e in course.entries],
                pending=[view(e) for e in course.pending],
                displaced=[
                    DisplacedView(
                        entry=view(d.entry), reason=displaced_reason(d.entry, d.reason, lang)
                    )
                    for d in course.displaced
                ],
                uncovered=course.uncovered_topics,
                needs_another_problem=course.needs_another_problem,
                messages=course.messages,
            )
        )
    planned = {c.course_id for c in courses}
    for course_id in store.course_ids():
        if course_id in planned:
            continue
        try:
            record = store.course(course_id)
        except HTTPException:  # unreadable courses are reported by /courses
            continue
        courses.append(
            CourseToday(
                course_id=course_id,
                title=record.title,
                exam_date=record.exam_date,
                ready=False,
                messages=["Upload material and build the knowledge base to get a plan."],
            )
        )
    return TodayView(
        date=at.astimezone(zone).date(),
        generated_at=plan_.generated_at,
        timezone=plan_.timezone,
        daily_minutes=plan_.daily_minutes,
        total_minutes=sum(c.planned_minutes for c in courses),
        allocations=plan_.allocations,
        courses=courses,
    )
