"""Exam-shaped work: mixed items, timed mock and error-log review (spec §4); the sealed
paper lives in `plan_sealed`.

Endgame is the last ~20% of the runway. A timed mock holds 20-90 minutes of timed work (its
review time comes on top and must fit the day), drawn from past-exam items first and weighted
by concept exam weight; its reason says when no past-exam item was available.
"""

from __future__ import annotations

import math
from datetime import timedelta

from lecturepilot.study.items import Item
from lecturepilot.study.plan_context import CourseContext, attempt_minutes
from lecturepilot.study.plan_models import PlanEntry
from lecturepilot.study.plan_reserve import spare_fresh
from lecturepilot.study.plan_sealed import review_minutes

MOCK_MAX_MINUTES = 90
MOCK_MIN_MINUTES = 20
MOCK_SPACING_DAYS = 3
ERROR_REVIEW_ITEMS = 3
ERROR_REVIEW_MINUTES = 2


def mock_exam(ctx: CourseContext, minutes: int, taken: set[str]) -> PlanEntry | None:
    cal = ctx.cal
    if not cal.endgame or cal.final_day or any(a.mode == "mock" for a in ctx.state.open_attempts()):
        return None
    recent = [
        a
        for a in ctx.mode_committed("mock")
        if cal.today - cal.local_date(a.committed_at) < timedelta(days=MOCK_SPACING_DAYS)
    ]
    work_cap = min(MOCK_MAX_MINUTES, math.floor(minutes / 1.25))
    if recent or work_cap < MOCK_MIN_MINUTES:
        return None
    pool = [i for i in ctx.items.values() if ctx.usable(i) and ctx.fresh(i.id) and i.applied]
    pool.sort(key=lambda i: (i.origin != "past_exam", i.est_minutes, i.id))
    chosen: list[Item] = []
    spent = set(taken)
    added = True
    while added:  # one item per concept per pass, heaviest concepts first
        added = False
        for concept_id in sorted(ctx.concepts, key=lambda c: (-ctx.weight(c), c)):
            used = sum(i.est_minutes for i in chosen)
            pick = next(
                (
                    i
                    for i in pool
                    if concept_id in i.concept_ids
                    and i.id not in spent
                    and spare_fresh(ctx, i, spent)
                    and used + i.est_minutes <= work_cap
                ),
                None,
            )
            if pick is not None:
                chosen.append(pick)
                spent.add(pick.id)
                added = True
    work = sum(i.est_minutes for i in chosen)
    if len(chosen) < 2 or work < MOCK_MIN_MINUTES or work + review_minutes(work) > minutes:
        return None
    past = sum(i.origin == "past_exam" for i in chosen)
    source = (
        "past-exam items"
        if past == len(chosen)
        else "past-exam and exam-style practice items"
        if past
        else "exam-style practice items (no past-exam item available)"
    )
    concepts = sorted({c for i in chosen for c in i.concept_ids})
    total = sum(ctx.weight(c) for c in ctx.concepts) or 1.0
    covered = round(100 * sum(ctx.weight(c) for c in concepts) / total)
    return PlanEntry(
        course_id=ctx.course_id,
        kind="mock",
        mode="mock",
        item_ids=[i.id for i in chosen],
        concept_ids=concepts,
        est_minutes=work + review_minutes(work),
        hide_method_title=True,
        reason=f"Timed mock ({work} min) from {source}, weighted by exam weight and covering "
        f"{covered}% of it; endgame of the runway",
    )


def error_review(ctx: CourseContext, minutes: int) -> PlanEntry | None:
    """Optional recap of named errors not re-practiced since; only in leftover minutes."""
    if not ctx.cal.endgame or minutes < ERROR_REVIEW_MINUTES:
        return None
    seen: set[str] = set()
    picked = []
    limit = min(ERROR_REVIEW_ITEMS, minutes // ERROR_REVIEW_MINUTES)
    for attempt in reversed(ctx.evidence_attempts):
        if not (attempt.named_error and attempt.verified) or attempt.named_error in seen:
            continue
        if any(
            later.family_id == attempt.family_id
            and (later.commit_seq or 0) > (attempt.commit_seq or 0)
            for later in ctx.evidence_attempts
        ):
            continue  # practised again since: the recap is done
        seen.add(attempt.named_error)
        picked.append(attempt)
        if len(picked) == limit:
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
    spent = set(taken)
    covered = set(busy) | {
        c
        for a in ctx.mode_committed("mixed")
        if ctx.cal.local_date(a.committed_at) == ctx.cal.today
        for c in a.concept_ids
    }  # mixed work already done today counts, so replanning cannot drain the bank
    for candidate in pool:
        if covered & set(candidate.concept_ids) or not spare_fresh(ctx, candidate, spent):
            continue
        picked.append(candidate)
        spent.add(candidate.id)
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
