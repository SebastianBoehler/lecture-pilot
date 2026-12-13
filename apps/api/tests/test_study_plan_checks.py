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


def one_check_per_concept(result) -> None:
    concepts = [c for e in [*result.entries, *result.more] for c in e.concept_ids]
    assert len(concepts) == len(set(concepts)), [
        (e.kind, e.concept_ids) for e in [*result.entries, *result.more]
    ]


def test_deferred_reentry_reserves_its_concepts_from_reviews() -> None:
    from test_study_pace import kb

    snapshot, s = kb(4, chain=False), skip(Stream())
    for n, c in enumerate("pqrs"):
        s.attempt(f"l{c}", f"{c}1", T0 + n * timedelta(minutes=10))
        s.attempt(f"k{c}", f"{c}3", T0 + DAY + n * timedelta(minutes=10))
    result = today(s, snapshot, T0 + 8 * DAY, minutes=1)  # nothing fits: all is keep-going
    assert result.reentry is not None
    one_check_per_concept(result)


def test_no_practice_on_a_concept_whose_check_waits_for_sleep() -> None:
    from test_study_pace import kb

    snapshot, s = kb(3, chain=False), skip(Stream())
    evening = T0 + timedelta(hours=13)  # 22:00
    for n, c in enumerate("pqr"):
        s.attempt(f"l{c}", f"{c}1", evening + n * timedelta(minutes=10))
    morning = evening + timedelta(hours=9)  # the next day, before the 12 h minimum
    result = today(s, snapshot, morning, minutes=240)
    held = {c for sched in result.schedule
            if sched.earliest_at and sched.earliest_at > morning for c in sched.concept_ids}  # fmt: skip
    assert held
    practised = {c for e in [*result.entries, *result.more] for c in e.concept_ids}
    assert not held & practised


def test_open_placement_probes_count_against_the_bound() -> None:
    from lecturepilot.study.events import ItemIssued
    from study_test_helpers import plan_one

    names = "abcdefghijkl"
    kb = knowledge(
        [concept(c, 1.0) for c in names],
        [item(f"{c}{n}", [c], family=f"f{c}", est=3, form="recall") for c in names
         for n in (1, 2, 3)],
    )  # fmt: skip
    s = Stream()
    for n, c in enumerate(names[:6]):  # six issued, none answered yet (18 min reserved)
        s.add(ItemIssued, T0 + n * timedelta(minutes=1), f"{c}1", 1,
              attempt_id=f"open-{c}", mode="placement")  # fmt: skip
    result = plan_one(s, kb, course(None), T0 + timedelta(minutes=10), minutes=240)
    more = [e for e in [*result.entries, *result.more] if e.kind == "placement"]
    assert 6 + len(more) <= 8 and 18 + sum(e.est_minutes for e in more) <= 20


def test_placement_is_issued_only_from_the_plan(client) -> None:
    from study_api_support import seed

    course_id = seed(client)
    url = f"/courses/{course_id}/study/attempts"
    direct = client.post(url, json={"item_id": "fr-one", "mode": "placement"})
    assert direct.status_code == 409


def test_an_unavoidable_shortfall_is_explicit_and_its_proposal_valid() -> None:
    kb = knowledge([concept("p")], [item(f"p{n}", ["p"], family=f"f{n}", est=90) for n in (1, 2)])
    s = skip(Stream())
    result = today(s, kb, T0, exam=T0.date() + 2 * DAY, minutes=10)
    risk = result.deadline_risk
    assert risk is not None and risk.unavoidable
    proposal = risk.proposal
    assert proposal.kind == "add_minutes" and proposal.minutes_per_day == 60
    assert not proposal.concept_ids
