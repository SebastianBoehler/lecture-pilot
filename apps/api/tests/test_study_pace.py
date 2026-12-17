"""Pace (PACE.md): the learner is the only bottleneck; mastery needs later study days."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from lecturepilot.study.events import PlanOverridden
from lecturepilot.study.plan_models import StudyBudget
from lecturepilot.study.planner import plan
from study_test_helpers import T0, Stream, concept, course, item, knowledge, plan_input

DAY = timedelta(days=1)
SESSIONS = (timedelta(hours=-1), timedelta(hours=4), timedelta(hours=10))  # 8:00 13:00 19:00


def kb(n: int = 3, chain: bool = True):
    names = [chr(ord("p") + i) for i in range(n)]
    concepts = [
        concept(c, float(n - i), prerequisites=[names[0]] if chain and i == n - 1 else [])
        for i, c in enumerate(names)
    ]
    items = [
        item(f"{c}{k}", [c], family=f"f{c}{(k + 1) // 2}", est=4)
        for c in names
        for k in (1, 2, 3, 4)
    ]
    return knowledge(concepts, items)


def today(s: Stream, snapshot, at: datetime, exam: date | None = None, minutes: int = 270):
    data = plan_input(s, snapshot, course(exam), at)
    return plan([data], at, StudyBudget(default_minutes=minutes, timezone="UTC")).course("c1")


def work(s: Stream, entries, at: datetime, tag: str) -> datetime:
    """The learner does every entry, passing; returns the time after the session."""
    for n, entry in enumerate(e for e in entries if e.item_ids and e.kind != "resume"):
        s.attempt(f"{tag}-{n}", entry.item_ids[0], at, mode=entry.mode or "new")
        at += timedelta(minutes=8)
    return at


def skip(s: Stream) -> Stream:
    s.add(PlanOverridden, T0 - DAY, action="skip_placement")
    return s


def test_fast_learner_masters_on_day_two_and_is_never_held_back() -> None:
    snapshot, s = kb(), skip(Stream())
    first_secure: dict[str, int] = {}
    for day in range(7):
        for k, offset in enumerate(SESSIONS):
            at = T0 + day * DAY + offset
            result = today(s, snapshot, at)
            for sched in result.schedule:
                if sched.phase == "mastery" and sched.last_attempt_id:
                    last = next(a for a in plan_input(s, snapshot, course(None), at).state.attempts
                                if a.attempt_id == sched.last_attempt_id)  # fmt: skip
                    assert (sched.due_on - last.committed_at.date()).days <= 2
            # keep going: today's entries, then everything offered beyond them
            work(s, [*result.entries, *result.more], at, f"d{day}s{k}")
        state = plan_input(s, snapshot, course(None), T0 + (day + 1) * DAY - timedelta(hours=1))
        for cid, track in state.state.concepts.items():
            if track.state == "demonstrated_after_delay":
                first_secure.setdefault(cid, day)
    # every concept, including `r` that waits for `p`, is learned on day 0 and mastered on day 2
    assert first_secure == {"p": 2, "q": 2, "r": 2}


def test_same_day_passes_never_master_and_stop_same_day_drilling() -> None:
    snapshot, s = kb(chain=False), skip(Stream())
    at = T0
    for k in range(3):
        result = today(s, snapshot, at)
        passed_today = {c for a in plan_input(s, snapshot, course(None), at).state.committed()
                        for c in a.concept_ids}  # fmt: skip
        reviews = [e for e in [*result.entries, *result.more] if e.kind == "review"]
        assert not {c for e in reviews for c in e.concept_ids} & passed_today
        at = work(s, [*result.entries, *result.more], at, f"s{k}") + timedelta(hours=3)
    state = plan_input(s, snapshot, course(None), at).state
    assert {t.state for t in state.concepts.values()} == {"independent_once"}


def test_first_check_after_23_hours_then_second_after_24() -> None:
    snapshot, s = kb(chain=False), skip(Stream())
    s.attempt("l", "p1", T0)  # 9:00
    s.attempt("c1", "p3", T0 + timedelta(hours=23))  # 8:00 next morning
    s.attempt("c2", "p2", T0 + timedelta(hours=47))  # 8:00 the morning after
    state = plan_input(s, snapshot, course(None), T0 + 3 * DAY).state
    assert state.concepts["p"].state == "demonstrated_after_delay"


def test_check_waits_for_one_sleep_and_says_when() -> None:
    snapshot, s = kb(chain=False), skip(Stream())
    s.attempt("l", "p1", T0 + timedelta(hours=13))  # 22:00
    early = today(s, snapshot, T0 + DAY - timedelta(hours=2))  # next day 7:00, 9 h later
    assert not [e for e in early.entries if e.kind == "review" and "p" in e.concept_ids]
    waits = [m for m in early.messages if m.code == "check_waits_for_sleep"]
    assert [m.params["at"] for m in waits] == ["2026-12-02T10:05:00+00:00"]
    later = today(s, snapshot, T0 + DAY + timedelta(hours=2))
    review = next(e for e in later.entries if e.kind == "review")
    assert (review.check_phase, review.mastery_step) == ("mastery", 1)


def test_mastery_check_is_pulled_forward_when_the_multiplier_stretches_it() -> None:
    snapshot, s = kb(4, chain=False), skip(Stream())
    for n, c in enumerate("pqrs"):
        s.attempt(f"l{c}", f"{c}1", T0 + n * timedelta(minutes=10))
        s.attempt(f"k{c}", f"{c}3", T0 + DAY + n * timedelta(minutes=10))  # confident check 1
    result = today(s, snapshot, T0 + 2 * DAY + timedelta(hours=1))
    sched = next(x for x in result.schedule if x.family_id == "fp2")
    assert (sched.multiplier, sched.mastery_step, sched.intended_gap_days) == (2.0, 2, 2)
    pulled = [e for e in result.entries if e.pulled_forward]
    assert pulled and all(e.check_phase == "mastery" and e.mastery_step == 2 for e in pulled)


def test_missed_days_spread_overdue_reviews_without_a_backlog() -> None:
    snapshot, s = kb(6, chain=False), skip(Stream())
    for n, c in enumerate("pqrstu"):
        s.attempt(f"l{c}", f"{c}1", T0 + n * timedelta(minutes=10))
    result = today(s, snapshot, T0 + 3 * DAY, minutes=24)  # two missed days, 24 min today
    planned = [e for e in result.entries if e.kind == "review"]
    waiting = [e for e in result.more if e.kind == "review"]
    assert sum(e.est_minutes for e in planned) <= 12 and planned
    assert len(planned) + len(waiting) == 6
    assert not [d for d in result.displaced if d.entry.kind == "review"]
    assert result.reentry is None


def test_reentry_starts_with_a_short_uncued_recall_and_replans_from_it() -> None:
    snapshot, s = kb(4, chain=False), skip(Stream())
    for n, c in enumerate("pqrs"):
        s.attempt(f"l{c}", f"{c}1", T0 + n * timedelta(minutes=10))
        s.attempt(f"k{c}", f"{c}3", T0 + DAY + n * timedelta(minutes=10))
    back = T0 + 8 * DAY
    result = today(s, snapshot, back)
    warm = [e for e in result.entries if e.kind == "reentry"]
    assert result.reentry is not None and result.reentry.days_away == 6
    assert result.reentry.concept_ids == ["p", "q", "r"]  # most weight x decay first
    assert [e.concept_ids for e in warm] == [["p"], ["q"], ["r"]]
    assert all(e.hide_method_title and e.mode == "review" for e in warm)
    assert result.entries[0].kind == "reentry"
    work(s, warm, back, "w")
    after = today(s, snapshot, back + timedelta(hours=2))
    assert after.reentry is not None and after.reentry.remaining == []
    assert not [e for e in after.entries if e.kind == "reentry"]
    state = plan_input(s, snapshot, course(None), back + timedelta(hours=2)).state
    assert state.concepts["p"].state == "demonstrated_after_delay"  # the recall counted


def test_deadline_risk_proposes_minutes_then_topics_to_set_aside() -> None:
    snapshot, s = kb(8, chain=False), skip(Stream())
    tight = today(s, snapshot, T0, exam=T0.date() + 3 * DAY, minutes=20)
    risk = tight.deadline_risk
    assert risk is not None and risk.proposal.kind == "add_minutes"
    assert risk.needed_minutes > risk.capacity_minutes == 60
    assert risk.proposal.minutes_per_day == 50
    hopeless = today(s, snapshot, T0, exam=T0.date() + 2 * DAY, minutes=10)
    proposal = hopeless.deadline_risk.proposal
    assert proposal.kind == "deprioritise" and proposal.concept_ids
    assert "p" not in proposal.concept_ids  # the heaviest topic is kept
    s.add(PlanOverridden, T0, action="deprioritise", concept_ids=proposal.concept_ids)
    after = today(s, snapshot, T0 + timedelta(minutes=1), exam=T0.date() + 2 * DAY, minutes=10)
    offered = {c for e in [*after.entries, *after.more] for c in e.concept_ids}
    assert not offered & set(proposal.concept_ids)
    assert after.deadline_risk is None or after.deadline_risk.needed_minutes < (
        hopeless.deadline_risk.needed_minutes
    )
