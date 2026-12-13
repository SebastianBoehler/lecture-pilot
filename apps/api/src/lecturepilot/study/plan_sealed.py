"""The sealed past paper (spec §4): taken once, under exam conditions, 3-5 days before the exam.

A paper is the set of sealed items anchored to the same sealed material, in page order. It is
started by its first sealed-mock issue and complete when every item that is not flagged has a
sealed-mock attempt. A started paper resumes only its outstanding items (open attempts come
back as resumes); flagged items are left out with a message. One paper per exam: a started
paper wins, else the first by material digest.
"""

from __future__ import annotations

import math

from lecturepilot.study.items import Item
from lecturepilot.study.plan_calendar import SEALED_WINDOW
from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_models import PlanEntry


def review_minutes(total: int) -> int:
    return math.ceil(0.25 * total)


def _papers(ctx: CourseContext) -> dict[str, list[Item]]:
    papers: dict[str, list[Item]] = {}
    for item in ctx.sealed_items():
        key = item.anchors[0].material_digest if item.anchors else ""
        papers.setdefault(key, []).append(item)
    for items in papers.values():
        items.sort(key=lambda i: (i.anchors[0].page if i.anchors else 0, i.id))
    return papers


def sealed_paper(ctx: CourseContext, minutes: int) -> tuple[PlanEntry | None, list[str]]:
    papers = _papers(ctx)
    span = ctx.cal.window(SEALED_WINDOW)
    if not papers or span is None:
        return None, []
    attempted = {a.item_id for a in ctx.state.attempts if a.mode == "sealed_mock"}
    started = [k for k in sorted(papers) if any(i.id in attempted for i in papers[k])]
    items = papers[started[0] if started else sorted(papers)[0]]
    flagged = [
        i.id for i in items if i.id not in attempted and ctx.state.is_flagged(i.id, i.revision)
    ]
    outstanding = [i for i in items if i.id not in attempted and i.id not in flagged]
    notes = (
        [f"Sealed item(s) {', '.join(flagged)} were flagged and are left out of the paper."]
        if flagged
        else []
    )
    if not outstanding:
        return None, notes
    work = sum(i.est_minutes for i in outstanding)
    est = work + review_minutes(work)
    dates = f"{span[0].isoformat()} to {span[1].isoformat()}"
    today = ctx.cal.today
    over = "" if est <= minutes else f" (exceeds today's {minutes} min)"
    if started:
        reason = (
            f"Continue the sealed paper under exam conditions: {len(outstanding)} item(s) left"
            f"{over}"
        )
        return _entry(ctx, outstanding, est, reason), notes
    if today < span[0]:
        reserved = f"Sealed paper ({est} min) is reserved for {dates}."
        return None, notes + ([reserved] if ctx.cal.endgame else [])
    if today > span[1]:
        return None, notes + [f"The sealed-paper window ({dates}) passed; the paper stays sealed."]
    if est > minutes and today < span[1]:
        return None, notes + [
            f"Sealed paper needs {est} min under exam conditions; set aside the time on a day "
            f"before {span[1].isoformat()}."
        ]
    note = "" if est <= minutes else f"{over[:-1]}: last day of the window)"
    reason = f"Sealed past paper under exam conditions, {dates} before the exam{note}"
    return _entry(ctx, outstanding, est, reason), notes


def _entry(ctx: CourseContext, items: list[Item], est: int, reason: str) -> PlanEntry:
    return PlanEntry(
        course_id=ctx.course_id,
        kind="sealed_mock",
        mode="sealed_mock",
        item_ids=[i.id for i in items],
        concept_ids=sorted({c for i in items for c in i.concept_ids}),
        est_minutes=est,
        hide_method_title=True,
        reason=reason,
    )
