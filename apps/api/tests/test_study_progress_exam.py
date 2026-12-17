"""Short timed progress exams before the endgame: frequent exam-shaped feedback on what the
learner has already worked on, never on topics they have not met."""

from __future__ import annotations

from datetime import date, timedelta

from study_test_helpers import T0, Stream, concept, course, item, knowledge, plan_one


def standard_kb():
    """a -> b; c; d. Four items per concept, each its own family, as in real courses."""
    concepts = [
        concept("a", 3.0),
        concept("b", 2.0, prerequisites=["a"]),
        concept("c"),
        concept("d"),
    ]
    items = [item(f"{c}{n}", [c], family=f"f{c}{n}", est=4) for c in "abcd" for n in (1, 2, 3, 4)]
    return knowledge(concepts, items)


DAY = timedelta(days=1)
EXAM = date(2026, 12, 21)  # T0 is 2026-12-01 09:00 UTC: 20 days of runway


def _studied(*concepts: str) -> Stream:
    """Learned two days ago and passed once after a sleep: the next check is days away."""
    s = Stream()
    for c in concepts:
        s.attempt(f"l{c}", f"{c}1", T0 - 2 * DAY)
        s.attempt(
            f"k{c}", f"{c}3", T0 - DAY - timedelta(minutes=10)
        )  # another family: a real delayed check
    return s


def _exam(plan):
    return next((e for e in plan.entries if e.kind == "mock"), None)


def test_a_progress_exam_tests_topics_worked_on_before_today():
    plan = plan_one(_studied("a", "c", "d"), standard_kb(), course(EXAM), T0, minutes=120)
    assert plan.phase != "endgame"
    exam = _exam(plan)
    assert exam is not None and exam.mode == "mock" and len(exam.item_ids) >= 3
    assert set(exam.concept_ids) <= {"a", "c", "d"}  # b was never met
    assert not {"a1", "a3", "c1", "c3", "d1", "d3"} & set(exam.item_ids)  # fresh problems only
    assert exam.est_minutes <= 25 * 1.25 + 1


def test_no_progress_exam_before_three_topics_or_within_two_days_of_the_last():
    assert _exam(plan_one(_studied("a", "c"), standard_kb(), course(EXAM), T0, 120)) is None
    for days_ago, expected in ((1, False), (2, True)):
        s = _studied("a", "c", "d")
        s.attempt("m1", "b1", T0 - days_ago * DAY, mode="mock")
        plan = plan_one(s, standard_kb(), course(EXAM), T0, minutes=120)
        assert (_exam(plan) is not None) is expected


def test_a_topic_whose_check_is_owed_today_is_left_to_that_check():
    s = _studied("a", "c")
    s.attempt("ld", "d1", T0 - DAY)  # learned yesterday: its one-sleep check is due today
    assert _exam(plan_one(s, standard_kb(), course(EXAM), T0, minutes=120)) is None


def test_a_short_day_keeps_its_minutes_for_checks_and_new_work():
    s = _studied("a", "c", "d")
    assert _exam(plan_one(s, standard_kb(), course(EXAM), T0, minutes=30)) is None
