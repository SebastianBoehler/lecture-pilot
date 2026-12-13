"""Reviews and mixed work practise what went wrong: the weak facet, then the failed criterion,
without trading away authentic items."""

from __future__ import annotations

from datetime import timedelta

from test_study_facet_credit import T0, bound, crit, faceted

from study_test_helpers import Stream, concept, course, knowledge, plan_one


def bank(origin_recall: str = "exercise_sheet"):
    tried = faceted("p1", ["a"], [crit("r1", "recall"), crit("a1", "apply")], family="f", est=4)
    recall = faceted("s-recall", ["a"], [crit("r2", "recall")], family="f", est=4,
                     origin=origin_recall)  # fmt: skip
    apply = faceted("s-apply", ["a"], [crit("a2", "apply")], family="f", est=4)
    spare = faceted("s-spare", ["a"], [crit("a3", "apply")], family="f", est=4)
    return tried, knowledge([concept("a")], [tried, recall, apply, spare])


def review_items(s: Stream, kb) -> list[str]:
    result = plan_one(s, kb, course(None), T0 + timedelta(days=1, hours=2), minutes=240)
    return [i for e in [*result.entries, *result.more] if e.kind == "review" for i in e.item_ids]


def test_a_review_checks_the_facet_that_failed() -> None:
    tried, kb = bank()
    s = Stream()
    s.attempt("t1", "p1", T0, issue=bound(tried), outcomes={"r1": "unmet", "a1": "met"})
    # Without the failed recall, the applied sibling would come first.
    assert review_items(s, kb)[:1] == ["s-recall"]


def test_authentic_items_still_come_before_a_weak_facet_match() -> None:
    tried, kb = bank(origin_recall="generated")
    s = Stream()
    s.attempt("t1", "p1", T0, issue=bound(tried), outcomes={"r1": "unmet", "a1": "met"})
    assert review_items(s, kb)[:1] != ["s-recall"]


def test_an_error_stays_in_the_recap_until_it_is_solved() -> None:
    from study_test_helpers import item

    kb = knowledge([concept("a")], [item(f"e{n}", ["a"], family="f", est=4) for n in range(1, 6)])
    exam = (T0 + timedelta(days=3)).date()  # the plan day is in the endgame

    def recap(s: Stream) -> list[str]:
        at = T0 + timedelta(days=2, hours=3)
        result = plan_one(s, kb, course(exam), at, minutes=600)
        return [e.reason for e in [*result.entries, *result.more] if e.kind == "error_review"]

    s = Stream()
    s.attempt("x1", "e1", T0, met=(), unmet=("k1",), named_error="Sign slip")
    s.attempt("x2", "e2", T0 + timedelta(days=1), met=(), unmet=("k1",))  # missed again
    assert any("Sign slip" in r for r in recap(s))
    s.attempt("x3", "e3", T0 + timedelta(days=2))  # solved
    assert not any("Sign slip" in r for r in recap(s))
