"""Delayed checks across singleton families: a mastery check may use a fresh item of another
family, and a same-day (zero-gap) rehearsal happens only on the exam eve."""

from __future__ import annotations

from datetime import timedelta

from study_test_helpers import T0, Stream, concept, course, item, knowledge, plan_input
from test_study_pace import DAY, SESSIONS, skip, today, work


def singletons():
    return knowledge(
        [concept("p")], [item(f"p{k}", ["p"], family=f"f{k}", est=4) for k in (1, 2, 3)]
    )


def test_singleton_families_reach_mastery_on_fresh_items_without_repeats() -> None:
    snapshot, s = singletons(), skip(Stream())
    for day in range(5):
        for k, offset in enumerate(SESSIONS):
            at = T0 + day * DAY + offset
            result = today(s, snapshot, at)
            work(s, [*result.entries, *result.more], at, f"d{day}s{k}")
    state = plan_input(s, snapshot, course(None), T0 + 5 * DAY).state
    attempted = [a.item_id for a in state.attempts]
    assert len(attempted) == len(set(attempted)), attempted  # never the same item again
    assert state.concepts["p"].state == "demonstrated_after_delay"


def test_zero_gap_rehearsal_only_on_the_exam_eve() -> None:
    snapshot, s = singletons(), skip(Stream())
    exam = (T0 + 2 * DAY).date()  # the last study day is T0 + 1 day
    s.attempt("l", "p1", T0)
    first = today(s, snapshot, T0 + timedelta(hours=3), exam=exam)
    assert [sched.actual_gap_days for sched in first.schedule] == [1]
    s.attempt("c", "p2", T0 + DAY)  # the eve
    eve = today(s, snapshot, T0 + DAY + timedelta(hours=3), exam=exam)
    gaps = {sched.family_id: sched.actual_gap_days for sched in eve.schedule}
    assert gaps["f2"] == 0  # rehearsal on the exam eve, on the fresh p3
