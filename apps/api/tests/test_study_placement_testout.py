"""Only a fresh, unaided, verified pass tests a topic out of teaching; a worksheet item keeps
what the plan meant it to be (a placement probe teaches nothing)."""

from __future__ import annotations

from datetime import timedelta

from study_test_helpers import T0, Stream, concept, course, item, knowledge, plan_one


def kb():
    return knowledge(
        [concept("a", 2.0), concept("b", 1.0)],
        [item(f"{c}{n}", [c], family=f"f{c}", est=3, form="recall")
         for c in "ab" for n in (1, 2, 3, 4)],
    )  # fmt: skip


def taught_next(s: Stream) -> set[str]:
    """Concepts the plan wants to teach (a lesson or worked-example entry)."""
    result = plan_one(s, kb(), course(None), T0 + timedelta(hours=1), minutes=240)
    return {
        c for e in [*result.entries, *result.more] if e.kind in {"learn", "lesson"}
        for c in e.concept_ids
    }  # fmt: skip


def test_an_unaided_placement_pass_tests_the_topic_out() -> None:
    s = Stream()
    s.attempt("p", "a1", T0, mode="placement")
    assert "a" not in taught_next(s)


def test_an_assisted_placement_pass_still_gets_the_lesson() -> None:
    s = Stream()
    s.attempt("p", "a1", T0, mode="placement", help_level="prompt")
    assert "a" in taught_next(s)


def test_a_failed_worksheet_probe_gets_the_lesson_and_counts_as_placement() -> None:
    s = Stream()
    planned = {"worksheet_id": "w1", "entry_mode": "placement"}
    s.attempt("w", "a1", T0, mode="worksheet", issue=planned, met=(), unmet=("k1",))
    assert "a" in taught_next(s)
    result = plan_one(s, kb(), course(None), T0 + timedelta(hours=1), minutes=240)
    probes = [e for e in [*result.entries, *result.more] if e.kind == "placement"]
    assert all("a" not in e.concept_ids for e in probes)  # one probe per topic, already spent


def test_a_worksheet_item_planned_as_new_work_counts_as_taught() -> None:
    s = Stream()
    planned = {"worksheet_id": "w1", "entry_mode": "new"}
    s.attempt("w", "a1", T0, mode="worksheet", issue=planned, met=(), unmet=("k1",))
    assert "a" not in taught_next(s)


def test_a_legacy_worksheet_failure_no_longer_skips_teaching() -> None:
    s = Stream()
    s.attempt("w", "a1", T0, mode="worksheet", issue={"worksheet_id": "w1"}, met=(),
              unmet=("k1",))  # fmt: skip
    assert "a" in taught_next(s)


def test_a_practice_exam_first_teaches_what_it_missed_and_tests_out_what_it_passed() -> None:
    """Starting with a whole practice exam is a wide diagnostic: misses get lessons."""
    s = Stream()
    s.attempt("m1", "a1", T0, mode="mock", issue={"mock_id": "m"}, met=(), unmet=("k1",))
    s.attempt("m2", "b1", T0, mode="mock", issue={"mock_id": "m"})
    taught = taught_next(s)
    assert "a" in taught and "b" not in taught
