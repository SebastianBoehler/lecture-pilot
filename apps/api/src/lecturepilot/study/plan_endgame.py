"""Exam-shaped work: mixed items, timed mock, sealed paper and error-log review (spec §4).

Endgame is the last ~20% of the runway. The sealed paper is taken under exam conditions
3-5 days before the exam; a timed mock is built from past-exam items weighted by concept.
"""

from __future__ import annotations

import math
from datetime import timedelta

from lecturepilot.study.items import Item
from lecturepilot.study.plan_calendar import SEALED_WINDOW
from lecturepilot.study.plan_context import CourseContext, attempt_minutes
from lecturepilot.study.plan_models import PlanEntry

MOCK_MAX_MINUTES = 90
MOCK_MIN_MINUTES = 20
MOCK_SPACING_DAYS = 3
ERROR_REVIEW_ITEMS = 3
ERROR_REVIEW_MINUTES = 2


def _review_minutes(total: int) -> int:
    return math.ceil(0.25 * total)


def sealed_paper(ctx: CourseContext, minutes: int) -> tuple[PlanEntry | None, list[str]]:
    items = ctx.sealed_items()
    span = ctx.cal.window(SEALED_WINDOW)
    if not items or span is None or ctx.mode_committed("sealed_mock"):
        return None, []
    work = sum(i.est_minutes for i in items)
    est = work + _review_minutes(work)
    dates = f"{span[0].isoformat()} to {span[1].isoformat()}"
    today = ctx.cal.today
    if today < span[0]:
        return None, (
            [f"Sealed paper ({est} min) is reserved for {dates}."] if ctx.cal.endgame else []
        )
    if today > span[1]:
        return None, [f"The sealed-paper window ({dates}) passed; the paper stays sealed."]
    if est > minutes and today < span[1]:
        return None, [
            f"Sealed paper needs {est} min under exam conditions; set aside the time on a day "
            f"before {span[1].isoformat()}."
        ]
    note = "" if est <= minutes else f" (exceeds today's {minutes} min: last day of the window)"
    return (
        PlanEntry(
            course_id=ctx.course_id,
            kind="sealed_mock",
            mode="sealed_mock",
            item_ids=[i.id for i in items],
            concept_ids=sorted({c for i in items for c in i.concept_ids}),
            est_minutes=est,
            hide_method_title=True,
            reason=f"Sealed past paper under exam conditions, {dates} before the exam{note}",
        ),
        [],
    )


def mock_exam(ctx: CourseContext, minutes: int, taken: set[str]) -> PlanEntry | None:
    cal = ctx.cal
    if not cal.endgame or cal.final_day or any(a.mode == "mock" for a in ctx.state.open_attempts()):
        return None
    recent = [
        a
        for a in ctx.mode_committed("mock")
        if cal.today - cal.local_date(a.committed_at) < timedelta(days=MOCK_SPACING_DAYS)
    ]
    length = min(MOCK_MAX_MINUTES, minutes)
    if recent or length < MOCK_MIN_MINUTES:
        return None
    pool = [
        i
        for i in ctx.items.values()
        if ctx.usable(i) and ctx.fresh(i.id) and i.id not in taken and i.applied
    ]
    pool.sort(key=lambda i: (i.origin != "past_exam", i.est_minutes, i.id))
    chosen: list[Item] = []
    budget = length - _review_minutes(length)
    for concept_id in sorted(ctx.concepts, key=lambda c: (-ctx.weight(c), c)):
        pick = next((i for i in pool if concept_id in i.concept_ids and i not in chosen), None)
        used = sum(i.est_minutes for i in chosen)
        if pick is not None and used + pick.est_minutes <= budget:
            chosen.append(pick)
    if len(chosen) < 2:
        return None
    work = sum(i.est_minutes for i in chosen)
    return PlanEntry(
        course_id=ctx.course_id,
        kind="mock",
        mode="mock",
        item_ids=[i.id for i in chosen],
        concept_ids=sorted({c for i in chosen for c in i.concept_ids}),
        est_minutes=work + _review_minutes(work),
        hide_method_title=True,
        reason=f"Timed mock ({work} min) from past-exam-style items weighted by exam weight; "
        "endgame of the runway",
    )


def error_review(ctx: CourseContext) -> PlanEntry | None:
    if not ctx.cal.endgame:
        return None
    seen: set[str] = set()
    picked = []
    for attempt in reversed(ctx.state.committed()):
        if attempt.named_error and attempt.verified and attempt.named_error not in seen:
            seen.add(attempt.named_error)
            picked.append(attempt)
        if len(picked) == ERROR_REVIEW_ITEMS:
            break
    if not picked:
        return None
    return PlanEntry(
        course_id=ctx.course_id,
        kind="error_review",
        mode=None,
        item_ids=[a.item_id for a in picked],
        attempt_ids=[a.attempt_id for a in picked],
        concept_ids=sorted({c for a in picked for c in a.concept_ids}),
        est_minutes=ERROR_REVIEW_MINUTES * len(picked),
        reason="Error-log review before the exam: " + "; ".join(a.named_error for a in picked),
    )


def mixed_entries(ctx: CourseContext, taken: set[str], busy: set[str]) -> list[PlanEntry]:
    """Fresh applied items on concepts already passed at least once, method not named. At most
    one per concept per day, and none for a concept already reviewed today (`busy`)."""
    if ctx.cal.final_day:
        return []
    started = {c for c, t in ctx.state.concepts.items() if t.ever_passed}
    pool = [
        i
        for i in ctx.items.values()
        if ctx.usable(i)
        and ctx.fresh(i.id)
        and i.id not in taken
        and i.applied
        and set(i.concept_ids) <= started
    ]

    def need(i: Item) -> float:
        return sum(ctx.weight(c) * (1 - ctx.evidence(c)) for c in i.concept_ids)

    pool.sort(key=lambda i: (i.origin != "past_exam", -need(i), i.id))
    picked: list[Item] = []
    covered = set(busy)
    for candidate in pool:
        if not covered & set(candidate.concept_ids):
            picked.append(candidate)
            covered.update(candidate.concept_ids)
    share = round(100 * ctx.cal.mixed_share)
    return [
        PlanEntry(
            course_id=ctx.course_id,
            kind="mixed",
            mode="mixed",
            item_ids=[i.id],
            concept_ids=list(i.concept_ids),
            family_id=i.family_id,
            est_minutes=attempt_minutes(i),
            hide_method_title=True,
            reason=f"Mixed exam-style problem on a topic you have passed (method not named); "
            f"target share of today's time {share}%",
        )
        for i in picked
    ]
