from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from lecturepilot.study.events import ItemIssued, PlanOverridden
from lecturepilot.study.knowledge import McqChoice
from lecturepilot.study.plan_calendar import round_half_up
from study_test_helpers import (
    T0,
    Stream,
    codes,
    concept,
    course,
    item,
    knowledge,
    plan_one,
    standard_kb,
)

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
EXAM = date(2026, 12, 21)  # T0 is 2026-12-01 09:00 UTC


def _skip_placement(s: Stream) -> Stream:
    s.add(PlanOverridden, T0 - DAY, action="skip_placement")
    return s


def _kinds(plan) -> list[str]:
    return [e.kind for e in plan.entries]


def _schedule(plan, family):
    return next(s for s in plan.schedule if s.family_id == family)


def _demonstrated() -> Stream:
    s = Stream()
    s.attempt("t1", "a1", T0)  # learned on 2026-12-01
    s.attempt("t2", "a3", T0 + DAY)  # mastery check 1, one sleep later
    s.attempt("t3", "a2", T0 + 2 * DAY)  # mastery check 2 on a distinct item: demonstrated
    return s


def test_mastery_checks_follow_one_sleep_then_maintenance_spacing() -> None:
    s = Stream()
    s.attempt("t1", "a1", T0)
    sched = _schedule(plan_one(s, standard_kb(), course(EXAM), T0 + timedelta(hours=1)), "fa1")
    assert (sched.rule, sched.phase, sched.mastery_step) == ("success", "mastery", 1)
    assert sched.due_on == date(2026, 12, 2) and sched.intended_gap_days == 1
    assert sched.earliest_at == datetime(2026, 12, 2, tzinfo=UTC)  # next local day, >= 12 h
    s = _demonstrated()
    sched = _schedule(plan_one(s, standard_kb(), course(EXAM), T0 + 2 * DAY + HOUR), "fa1")
    assert (sched.phase, sched.mastery_step, sched.multiplier) == ("maintenance", None, 1.414)
    # 18 study days left on 2026-12-03; two confident delayed passes stretch the gap
    assert sched.intended_gap_days == round_half_up(0.2 * 18 * 1.414) == 5
    near = course(date(2026, 12, 3))  # first check before the exam stays one day out
    later = T0 + timedelta(hours=1)
    one = Stream()
    one.attempt("t1", "a1", T0)
    assert _schedule(plan_one(one, standard_kb(), near, later), "fa1").intended_gap_days == 1


def test_no_exam_date_spaces_maintenance_by_observed_pace() -> None:
    sched = _schedule(
        plan_one(_demonstrated(), standard_kb(), course(None), T0 + 2 * DAY + HOUR), "fa1"
    )
    # one concept secured over 3 study days: 3 open concepts take 9 days, plus 30 retention
    assert sched.phase == "maintenance" and "39 day horizon at your pace" in sched.reason
    assert sched.intended_gap_days == round_half_up(0.2 * 39 * sched.multiplier)


def test_failure_and_high_confidence_error_come_back_next_day() -> None:
    s = Stream()
    s.attempt("t1", "a1", T0, met=(), unmet=("k1",), confidence=4)
    s.attempt("t2", "c1", T0, met=(), unmet=("k1",), confidence=1)
    plan = plan_one(s, standard_kb(), course(EXAM), T0 + DAY)
    assert _schedule(plan, "fa1").rule == "high_confidence_error"
    assert _schedule(plan, "fc1").rule == "failure"
    assert {_schedule(plan, f).due_on for f in ("fa1", "fc1")} == {date(2026, 12, 2)}


def test_due_review_prefers_a_fresh_sibling_and_hides_the_method() -> None:
    s = Stream()
    s.attempt("t1", "a1", T0, met=(), unmet=("k1",))
    review = next(
        e for e in plan_one(s, standard_kb(), course(EXAM), T0 + DAY).entries if e.kind == "review"
    )
    assert review.item_ids == ["a2"] and review.hide_method_title
    assert "fresh sibling" in review.reason


def test_low_confidence_correct_mcq_is_revisited_without_choices() -> None:
    choices = [McqChoice(id="x", text="X"), McqChoice(id="y", text="Y")]
    kb = knowledge(
        [concept("a")],
        [
            item("m1", ["a"], family="fm", form="mcq", choices=choices, private={"mcq_key": "x"}),
            item("m2", ["a"], family="fm", form="mcq", choices=choices, private={"mcq_key": "y"}),
            item("m3", ["a"], family="fm", form="recall"),
        ],
    )
    s = Stream()
    s.attempt("t1", "m1", T0, confidence=2, grader="deterministic")
    plan = plan_one(s, kb, course(EXAM), T0 + DAY)
    assert _schedule(plan, "fm").rule == "low_confidence_mcq"
    review = next(e for e in plan.entries if e.kind == "review")
    assert review.item_ids == ["m3"]  # free-recall sibling preferred over another MCQ


def test_resume_open_attempt_first_and_estimates_include_correction() -> None:
    s = _skip_placement(Stream())
    s.attempt("t1", "a1", T0)
    s.add(ItemIssued, T0 + DAY, "c1", 1, attempt_id="t2", mode="new")
    plan = plan_one(s, standard_kb(), course(EXAM), T0 + DAY + timedelta(hours=1))
    first = plan.entries[0]
    assert (first.kind, first.attempt_ids, first.item_ids) == ("resume", ["t2"], ["c1"])
    assert first.est_minutes == 4 + 2  # answer + correction


def test_due_and_new_work_alternate() -> None:
    names = "pqrstu"
    kb = knowledge(
        [concept(c, 1.0) for c in names],
        [item(f"{c}{n}", [c], family=f"f{c}", est=4) for c in names for n in (1, 2, 3)],
    )
    s = Stream()
    for n, cid in enumerate("pqr"):  # outside the week of history that breaks queue ties
        s.attempt(f"t{n}", f"{cid}1", T0 - 8 * DAY, met=(), unmet=("k1",))
    plan = plan_one(s, kb, course(EXAM), T0, minutes=200)
    assert _kinds(plan) == ["review", "learn"] * 3
    recent = Stream()
    for n, cid in enumerate("pqr"):  # yesterday's new work tilts today towards reviews
        recent.attempt(f"t{n}", f"{cid}1", T0 - DAY, met=(), unmet=("k1",))
    tilted = _kinds(plan_one(recent, kb, course(EXAM), T0, minutes=200))
    assert tilted[:2] == ["review", "review"] and tilted.count("learn") == 3


def test_new_work_priority_follows_weight_and_prerequisites() -> None:
    s = _skip_placement(Stream())
    plan = plan_one(s, standard_kb(), course(EXAM), T0, minutes=200)
    learned = [e.concept_ids[0] for e in plan.entries if e.kind == "learn"]
    assert learned == ["a", "d", "c"]  # b waits for its prerequisite a
    blocked = next(u for u in plan.uncovered_topics if u.concept_id == "b")
    assert blocked.reason.code == "waiting_prerequisites"


def test_prerequisite_inherits_dependent_weight() -> None:
    kb = knowledge(
        [concept("base", 0.5), concept("top", 5.0, prerequisites=["base"]), concept("mid", 2.0)],
        [item(f"{c}{n}", [c], family=f"f{c}") for c in ("base", "top", "mid") for n in (1, 2)],
    )
    plan = plan_one(_skip_placement(Stream()), kb, course(EXAM), T0, minutes=200)
    assert [e.concept_ids[0] for e in plan.entries if e.kind == "learn"][0] == "base"


def test_first_acquisition_is_a_worked_example_then_attempt_block() -> None:
    plan = plan_one(_skip_placement(Stream()), standard_kb(), course(EXAM), T0)
    learn = next(e for e in plan.entries if e.kind == "learn")
    assert learn.worked_example_item_id and learn.worked_example_item_id not in learn.item_ids
    assert learn.est_minutes == 3 + 4 + 2


def test_two_failures_trigger_one_prerequisite_probe_before_more_teaching() -> None:
    s = Stream()
    s.attempt("t0", "a1", T0 - 3 * DAY, help_level="cue")  # a supported, b unlocked
    s.attempt("t1", "b1", T0, met=(), unmet=("k1",))
    s.attempt("t2", "b3", T0 + timedelta(hours=2), met=(), unmet=("k1",))
    plan = plan_one(s, standard_kb(), course(EXAM), T0 + DAY, minutes=200)
    probes = [e for e in plan.entries if e.kind == "probe"]
    assert len(probes) == 1 and probes[0].concept_ids == ["a"] and probes[0].mode == "probe"
    assert not any(e.kind == "review" and "b" in e.concept_ids for e in plan.entries)
    assert "review_waits_probe_today" in codes(plan.messages)


def test_reviews_interleave_confusable_concepts() -> None:
    s = Stream()
    for n, iid in enumerate(["a1", "a3", "c1", "d1"]):
        s.attempt(f"t{n}", iid, T0, met=(), unmet=("k1",))
    plan = plan_one(s, standard_kb(), course(EXAM), T0 + DAY, minutes=200)
    reviews = [e.concept_ids[0] for e in plan.entries if e.kind == "review"]
    assert sorted(reviews) == ["a", "c", "d"]  # one check per concept per day
    assert all(x != y for x, y in zip(reviews, reviews[1:]))
    assert "ad" in "".join(reviews) or "da" in "".join(reviews)


def test_mixed_share_rises_and_endgame_adds_mock_and_sealed_paper() -> None:
    kb = standard_kb()
    s = Stream()
    s.attempt("t0", "a1", T0 - 20 * DAY)
    early = plan_one(s, kb, course(EXAM), T0 - 15 * DAY)
    late = plan_one(s, kb, course(EXAM), T0 + 10 * DAY)
    assert early.mixed_share < late.mixed_share
    sealed_kb = knowledge(
        kb.concepts,
        [*kb.items, item("x1", ["a"], family="fx", origin="past_exam", est=30, status="sealed")],
    )
    for n, iid in enumerate(["b1", "c1", "d1"]):
        s.attempt(f"p{n}", iid, T0 - 19 * DAY)
    endgame = plan_one(s, sealed_kb, course(EXAM), T0 + 15 * DAY, minutes=120)  # exam - 5 d
    assert endgame.phase == "endgame"
    sealed = next(e for e in endgame.entries if e.kind == "sealed_mock")
    assert sealed.item_ids == ["x1"] and sealed.est_minutes == 30 + 8
    long_kb = knowledge(kb.concepts, [i.model_copy(update={"est_minutes": 8}) for i in kb.items])
    mock_day = plan_one(s, long_kb, course(EXAM), T0 + 16 * DAY, minutes=120)
    mock = next(e for e in mock_day.entries if e.kind == "mock")
    assert len(mock.item_ids) >= 2 and mock.mode == "mock"


def test_final_window_retrieval_for_every_passed_concept() -> None:
    s = Stream()
    s.attempt("t0", "c1", T0, help_level="cue")
    s.attempt("t1", "a1", T0 + 2 * DAY)
    plan = plan_one(s, standard_kb(), course(EXAM), T0 + 18 * DAY)  # exam - 2 d
    final = [x for x in plan.schedule if x.rule == "final_window"]
    reviewed = {e.concept_ids[0] for e in plan.entries if e.kind == "review"}
    assert {"a", "c"} <= reviewed
    assert all(x.due_on == date(2026, 12, 19) for x in final)


def test_placement_is_a_short_bounded_diagnostic_beside_new_topics() -> None:
    plan = plan_one(Stream(), standard_kb(), course(EXAM), T0)
    assert _kinds(plan)[:2] == ["placement", "learn"]
    probes = [e for e in plan.entries if e.kind == "placement"]
    assert [e.concept_ids[0] for e in probes] == ["a", "b", "d"]  # high-weight half
    assert all(e.mode == "placement" for e in probes)
    assert sum(e.est_minutes for e in probes) <= 20
    assert [(e.placement_step, e.placement_total) for e in probes] == [(1, 3), (2, 3), (3, 3)]
    s = Stream()
    s.attempt("t0", probes[0].item_ids[0], T0, mode="placement", met=("k1",))
    after = plan_one(s, standard_kb(), course(EXAM), T0 + timedelta(minutes=10))
    numbered = [
        (e.placement_step, e.placement_total) for e in after.entries if e.kind == "placement"
    ]
    assert numbered and numbered[0][0] == 2 and all(t == numbered[-1][0] for _, t in numbered)
    legacy = plan_one(_skip_placement(Stream()), standard_kb(), course(EXAM), T0)
    assert "placement" not in _kinds(legacy)


def test_placement_takes_short_recall_items_and_never_long_papers() -> None:
    names = "abcdefghij"
    kb = knowledge(
        [concept(c, 1.0) for c in names],
        [item(f"{c}1", [c], family=f"f{c}", est=38, origin="past_exam") for c in names]
        + [item(f"{c}{n}", [c], family=f"f{c}", est=1, form="recall") for c in names
           for n in (2, 3)],
    )  # fmt: skip
    probes = [e for e in plan_one(Stream(), kb, course(EXAM), T0).entries if e.kind == "placement"]
    assert 0 < len(probes) <= 8 and sum(e.est_minutes for e in probes) <= 20
    assert all(e.item_ids[0].endswith(("2", "3")) for e in probes)


def test_placement_stops_once_three_misses_make_the_result_clear() -> None:
    names = "abcdefgh"
    kb = knowledge(
        [concept(c, 1.0) for c in names],
        [item(f"{c}{n}", [c], family=f"f{c}", est=1) for c in names for n in (1, 2, 3)],
    )
    s = Stream()
    for n, c in enumerate("abc"):
        s.attempt(f"t{n}", f"{c}1", T0 + n * timedelta(minutes=5), mode="placement",
                  met=(), unmet=("k1",))  # fmt: skip
    plan = plan_one(s, kb, course(EXAM), T0 + timedelta(hours=1))
    assert "placement" not in _kinds(plan)
    taught = {e.concept_ids[0] for e in [*plan.entries, *plan.more] if e.kind == "learn"}
    assert {"a", "b", "c"} <= taught  # missed probes are taught


def test_every_entry_has_a_reason() -> None:
    s = Stream()
    s.attempt("t1", "a1", T0, met=(), unmet=("k1",))
    plan = plan_one(s, standard_kb(), course(EXAM), T0 + DAY, minutes=200)
    assert plan.entries and all(e.reason.strip() for e in plan.entries)
