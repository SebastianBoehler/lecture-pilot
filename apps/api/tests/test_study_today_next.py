"""The server-chosen next action and why there is none (Start never closes the day early)."""

from __future__ import annotations

from datetime import date, timedelta
from zoneinfo import ZoneInfo

from lecturepilot.study.events import PlanOverridden
from lecturepilot.study.plan_models import note
from lecturepilot.study_api.today_models import EntryView
from lecturepilot.study_api.today_next import next_action, waiting
from study_test_helpers import T0, Stream, concept, course, item, knowledge, plan_one

DAY = timedelta(days=1)
UTC = ZoneInfo("UTC")


def view(entry_id: str, **extra) -> EntryView:
    fields = dict(
        entry_id=entry_id,
        course_id="c1",
        kind="review",
        mode="review",
        text=note("review", n=1),
        item_ids=["x"],
        item_id="x",
        concept_ids=["a"],
        attempt_ids=[],
        est_minutes=6,
        hide_method_title=True,
        variant="standard",
    )
    return EntryView(**(fields | extra))


def test_open_sets_then_attempts_then_today_then_keep_going() -> None:
    mock = view("pm", kind="resume", item_ids=[], item_id=None, mock_id="m1")
    resume = view("pr", kind="resume", attempt_ids=["t1"], attempt_id="t1")
    today, later = view("p1"), view("p2")
    assert next_action([today, mock], [resume], [later]).kind == "set"
    assert next_action([today], [resume], [later]).attempt_id == "t1"
    assert next_action([today], [], [later]).entry_id == "p1"
    beyond = next_action([], [], [later])
    assert (beyond.entry_id, beyond.beyond_today) == ("p2", True)
    done = view("p3", item_id=None)  # every item already attempted today
    assert next_action([done], [], []) is None


def _kb():
    return knowledge([concept("a")], [item(f"a{n}", ["a"], family="fa") for n in (1, 2, 3)])


def _skipped() -> Stream:
    s = Stream()
    s.add(PlanOverridden, T0 - DAY, action="skip_placement")
    return s


def test_waiting_names_the_moment_a_check_counts_or_the_next_check_day() -> None:
    s = _skipped()
    s.attempt("l", "a1", T0 + timedelta(hours=13))  # 22:00
    morning = T0 + DAY - timedelta(hours=2)  # 7:00 next day, only 9 h later
    plan = plan_one(s, _kb(), course(None), morning)
    reason = waiting(plan, morning, UTC)
    assert reason.code == "waiting_for_sleep" and reason.until.hour == 10
    evening = T0 + timedelta(hours=14)  # same evening: the check is tomorrow
    plan = plan_one(s, _kb(), course(None), evening)
    assert waiting(plan, evening, UTC).code == "next_check"
    assert waiting(plan, evening, UTC).on == date(2026, 12, 2)


def test_waiting_reports_closed_exams_and_finished_work() -> None:
    plan = plan_one(_skipped(), _kb(), course(T0.date()), T0)
    assert waiting(plan, T0, UTC).code == "exam_today"
    empty = knowledge([concept("a")], [])
    plan = plan_one(_skipped(), empty, course(None), T0)
    assert waiting(plan, T0, UTC).code == "needs_problems"


def test_risk_proposals_carry_their_one_tap_request() -> None:
    from lecturepilot.study.plan_models import DeadlineRisk, RiskProposal
    from lecturepilot.study_api.today_next import risk_view

    more = DeadlineRisk(
        needed_minutes=200,
        capacity_minutes=60,
        proposal=RiskProposal(kind="add_minutes", minutes_per_day=50),
    )
    accept = risk_view(more, "c1", 20).proposal.accept
    assert (accept.method, accept.path) == ("POST", "/courses/c1/study/overrides")
    assert accept.body == {"kind": "set_course_minutes", "value": 70}
    aside = more.model_copy(
        update={"proposal": RiskProposal(kind="deprioritise", concept_ids=["x", "y"])}
    )
    assert risk_view(aside, "c1", 20).proposal.accept.body == {
        "kind": "deprioritise",
        "concept_ids": ["x", "y"],
    }
    assert risk_view(None, "c1", 20) is None
