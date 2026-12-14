"""Pass first: the learner's relevance call scales weights, and when time is short the core
(the heaviest topics up to a pass) is learned before anything else."""

from __future__ import annotations

from datetime import timedelta

from lecturepilot.study.events import PlanOverridden
from lecturepilot.study.plan_core import core_concepts
from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_calendar import course_calendar
from study_test_helpers import (
    T0,
    Stream,
    codes,
    concept,
    course,
    item,
    knowledge,
    plan_input,
    plan_one,
)

DAY = timedelta(days=1)


def bank(names: str, weights: dict[str, float] | None = None, **prereqs):
    concepts = [
        concept(c, (weights or {}).get(c, 1.0), prerequisites=prereqs.get(c, [])) for c in names
    ]
    items = [item(f"{c}{n}", [c], family=f"f{c}", est=4) for c in names for n in (1, 2, 3)]
    return knowledge(concepts, items)


def started(names: str = "") -> Stream:
    s = Stream()
    s.add(PlanOverridden, T0 - DAY, action="skip_placement")
    return s


def learned(plan) -> list[str]:
    return [e.concept_ids[0] for e in plan.entries if e.kind == "learn"]


def test_the_learners_relevance_call_orders_new_work() -> None:
    kb = bank("abc")
    s = started()
    assert learned(plan_one(s, kb, course(T0.date() + 40 * DAY), T0, minutes=200))[0] == "a"
    s.add(PlanOverridden, T0, action="set_relevance", concept_ids=["c"], relevance="core")
    s.add(PlanOverridden, T0, action="set_relevance", concept_ids=["a"], relevance="skip")
    plan = plan_one(s, kb, course(T0.date() + 40 * DAY), T0 + timedelta(minutes=1), minutes=200)
    assert learned(plan)[0] == "c" and "a" not in learned(plan)
    s.add(PlanOverridden, T0, action="set_relevance", concept_ids=["a"], relevance="normal")
    back = plan_one(s, kb, course(T0.date() + 40 * DAY), T0 + timedelta(minutes=2), minutes=200)
    assert "a" in learned(back)


def test_a_skipped_prerequisite_does_not_block_what_builds_on_it() -> None:
    kb = bank("ab", b=["a"])
    s = started()
    s.add(PlanOverridden, T0, action="set_relevance", concept_ids=["a"], relevance="skip")
    plan = plan_one(s, kb, course(T0.date() + 40 * DAY), T0 + timedelta(minutes=1), minutes=200)
    assert learned(plan) == ["b"]


def test_the_core_reaches_a_pass_with_its_prerequisites() -> None:
    kb = bank("abcdef", {"a": 5.0, "b": 3.0}, a=["f"])
    s = started()
    data = plan_input(s, kb, course(T0.date() + 40 * DAY), T0)
    ctx = CourseContext(data, course_calendar(data.course, data.state, T0, "UTC"))
    assert core_concepts(ctx) == {"a", "b", "f"}  # 8 of 12 >= 60 %, plus a's prerequisite


def test_short_of_time_topics_outside_the_core_wait_for_keep_going() -> None:
    names = "abcdefghij"
    kb = bank(names, {"a": 4.0, "b": 4.0})  # a and b carry 8 of 16
    s = started()
    exam = T0.date() + 2 * DAY
    plan = plan_one(s, kb, course(exam), T0, minutes=20)
    assert "pass_first" in codes(plan.messages)
    assert set(learned(plan)) <= {"a", "b", "c", "d"}  # the core: 10 of 16 >= 60 %
    waiting = {e.concept_ids[0] for e in plan.more if e.kind == "learn"}
    assert waiting and waiting.isdisjoint({"a", "b"})
    roomy = plan_one(s, kb, course(T0.date() + 60 * DAY), T0, minutes=20)
    assert "pass_first" not in codes(roomy.messages)  # enough time: no hold-back


def test_while_core_topics_wait_on_a_prerequisite_the_rest_does_not_fill_the_day() -> None:
    """A fresh start: part of the core waits on a topic learned today (or a placement
    check). The spare minutes are not filled with topics outside the core; the plan grows
    again once the core opens up, and the rest waits under Keep going."""
    kb = bank("abcdefghij", {"a": 4.0, "b": 4.0}, b=["a"])
    plan = plan_one(started(), kb, course(T0.date() + 2 * DAY), T0, minutes=60)
    assert "pass_first" in codes(plan.messages)
    assert set(learned(plan)) <= {"a", "c", "d"}  # b waits for a; e..j are outside the core
    waiting = {e.concept_ids[0] for e in plan.more if e.kind == "learn"}
    assert {"e", "f"} <= waiting
