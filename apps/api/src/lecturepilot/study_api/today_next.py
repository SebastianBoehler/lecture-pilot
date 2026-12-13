"""The server's next action for a course, why there is none, and the one-tap risk proposal.

Start never shows a day-closed state while ready work exists: beyond today's minutes the next
action comes from the keep-going list. Only when nothing is ready does `waiting` say why.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from lecturepilot.study.plan_models import CoursePlan, DeadlineRisk
from lecturepilot.study_api.today_models import (
    Accept,
    DeadlineRiskView,
    EntryView,
    NextAction,
    ProposalView,
    Waiting,
)


def next_action(
    entries: list[EntryView], pending: list[EntryView], more: list[EntryView]
) -> NextAction | None:
    current = [*entries, *pending]
    for entry in current:  # an open mock or worksheet gates everything else
        if entry.mock_id or entry.worksheet_id:
            return NextAction(
                kind="set",
                entry_id=entry.entry_id,
                mock_id=entry.mock_id,
                worksheet_id=entry.worksheet_id,
            )
    for entry in current:
        if entry.kind == "resume" and entry.attempt_id:
            return NextAction(kind="attempt", entry_id=entry.entry_id, attempt_id=entry.attempt_id)
    for entry in entries:
        if entry.item_id is not None or not entry.item_ids:
            return NextAction(kind="entry", entry_id=entry.entry_id)
    if more:
        return NextAction(kind="entry", entry_id=more[0].entry_id, beyond_today=True)
    return None


def waiting(course: CoursePlan, now: datetime, zone: ZoneInfo) -> Waiting:
    if course.status in ("exam_today", "exam_passed"):
        return Waiting(code=course.status)
    if any(m.code == "course_paused" for m in course.messages):
        return Waiting(code="paused")
    sleeps = [
        s.earliest_at
        for s in course.schedule
        if s.phase == "mastery" and s.earliest_at is not None and s.earliest_at > now
    ]
    soonest = min(sleeps, default=None)
    if soonest is not None and soonest.astimezone(zone).date() <= course.today:
        return Waiting(code="waiting_for_sleep", until=soonest)
    later = [s.due_on for s in course.schedule if s.due_on and s.due_on > course.today]
    later += [s.astimezone(zone).date() for s in sleeps]
    if later:
        return Waiting(code="next_check", on=min(later))
    if course.needs_another_problem:
        return Waiting(code="needs_problems")
    return Waiting(code="all_done")


def risk_view(risk: DeadlineRisk | None, course_id: str, time_available: int):
    if risk is None:
        return None
    proposal = risk.proposal
    path = f"/courses/{course_id}/study/overrides"
    if proposal.kind == "add_minutes":
        value = time_available + (proposal.minutes_per_day or 0)
        body = {"kind": "set_course_minutes", "value": value}
    else:
        body = {"kind": "deprioritise", "concept_ids": list(proposal.concept_ids)}
    return DeadlineRiskView(
        needed_minutes=risk.needed_minutes,
        capacity_minutes=risk.capacity_minutes,
        unavoidable=risk.unavoidable,
        proposal=ProposalView(
            kind=proposal.kind,
            minutes_per_day=proposal.minutes_per_day,
            concept_ids=list(proposal.concept_ids),
            accept=Accept(method="POST", path=path, body=body),
        ),
    )
