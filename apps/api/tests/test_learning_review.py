"""Regression cases at the boundaries between acquisition, assessment and review."""

from datetime import timedelta

import pytest

from lecturepilot.study.events import SelfMarked
from lecturepilot.study.ingest.rubric import rubric
from lecturepilot.study_api.attempt_views import CourseData
from lecturepilot.study_api.help_content import choose_sibling
from lecturepilot.study_api.set_views import summary
from study_test_helpers import Stream, T0, concept, course, item, knowledge, plan_one, plan_input
from test_study_facet_credit import bound, faceted
from test_study_pace import skip
from test_study_progress_exam import DAY, EXAM, standard_kb


def data(s, kb):
    state = plan_input(s, kb, course(EXAM), T0).state
    return CourseData(None, "c1", None, kb, None, s.events, state)


@pytest.mark.parametrize("mode", ["mock", "probe", "placement"])
def test_first_miss_teaches_before_another_test(mode):
    s = skip(Stream())
    s.attempt("x", "a1", T0 - DAY, mode=mode, could_not_start=True)
    p = plan_one(s, standard_kb(), course(EXAM), T0, 120)
    assert [e.kind for e in p.entries if "a" in e.concept_ids] == ["learn"]


def test_could_not_start_does_not_unlock_a_dependent():
    s = skip(Stream())
    s.attempt("x", "a1", T0, could_not_start=True)
    p = plan_one(s, standard_kb(), course(EXAM), T0 + timedelta(hours=1), 120)
    assert "b" not in {c for e in p.entries + p.more for c in e.concept_ids}
    assert any("c" in e.concept_ids for e in p.entries)


def test_deadline_never_drops_the_kept_topics_foundation():
    kb = knowledge(
        [concept("z"), concept("a", prerequisites=["z"])],
        [item(c + str(j), [c], est=30) for c in "za" for j in range(4)],
    )
    p = plan_one(skip(Stream()), kb, course((T0 + 2 * DAY).date()), T0, 30)
    assert p.deadline_risk.proposal.concept_ids == ["a"]


def test_separate_families_can_supply_an_example_and_help():
    kb = standard_kb()
    p = plan_one(skip(Stream()), kb, course(EXAM), T0, 120)
    a = next(e for e in p.entries if e.concept_ids == ["a"])
    assert a.worked_example_item_id == "a2"
    assert choose_sibling(data(Stream(), kb), kb.item("a1")).id == "a2"
    short = knowledge([concept("a")], kb.items[:3])
    assert choose_sibling(data(Stream(), short), short.item("a1")) is None


def test_dispute_keeps_the_exam_result_open():
    s = Stream()
    s.attempt("x", "a1", T0 - DAY, mode="mock", met=(), unmet=("k1",), finish=False)
    s.add(SelfMarked, T0 - DAY / 2, "a1", 1, attempt_id="x", criteria_met=["k1"])
    d = data(s, standard_kb())
    assert d.record("x").unverified_reason == "disputed"
    result = summary(d, ["a1"], {"a1": "x"})
    assert result.unresolved_item_ids == ["a1"]
    assert result.score == result.by_concept[0].score == result.graded_items == 0


def test_multitopic_rubric_maps_only_the_step_actually_assessed():
    criteria = rubric(
        [
            dict(text="apply A", points=1, facet="apply", concept_id="a"),
            dict(text="explain B", points=1, facet="explain", concept_id="b"),
        ],
        "free_response",
        ["a", "b"],
        False,
    )
    i = faceted("i", ["a", "b"], criteria)
    s = Stream()
    s.attempt(
        "t",
        "i",
        T0 - DAY,
        issue=bound(i),
        outcomes={criteria[0].id: "met", criteria[1].id: "unmet"},
    )
    d = data(s, knowledge([concept("a"), concept("b")], [i]))
    assert d.state.concepts["a"].state == "independent_once"
    assert d.state.concepts["b"].state == "needs_work"
    result = summary(d, ["i"], {"i": "t"})
    assert [(c.score, c.max_score) for c in result.by_concept] == [(1, 1), (0, 1)]
    assert [c.named_errors for c in result.by_concept] == [[], ["sign error"]]


def test_first_partial_mock_teaches_only_the_missing_topic():
    criteria = rubric(
        [dict(text=c, points=1, facet="apply", concept_id=c) for c in "ab"],
        "free_response",
        ["a", "b"],
        False,
    )
    task = faceted("joint", ["a", "b"], criteria)
    s = skip(Stream())
    s.attempt(
        "t",
        task.id,
        T0 - DAY,
        mode="mock",
        issue=bound(task),
        outcomes={criteria[0].id: "met", criteria[1].id: "unmet"},
    )
    bank = standard_kb()
    p = plan_one(s, knowledge(bank.concepts, [*bank.items, task]), course(EXAM), T0, 120)
    assert [e.kind for e in p.entries if "b" in e.concept_ids] == ["learn"]
    assert not any(e.kind == "learn" and "a" in e.concept_ids for e in p.entries)


def test_copy_does_not_reuse_superseded_item_index():
    kb = standard_kb()
    old = kb.item_revision("a1", 1)
    current = old.model_copy(update={"revision": 2})
    updated = kb.model_copy(update={"items": [current], "item_history": [old]})
    assert updated.item_revision("a1", 2) is current
    assert updated.item_revision("a1", 1) is old
    assert updated.item_revision("a2", 1) is None
    assert kb.item_revision("a1", 2) is None


def test_closed_mock_returns_to_today_until_reviewed(client):
    from test_study_mock_routes import mocks, attempts, wait_grades

    from study_api_support import FakeStructured, grade_all, seed, use_models

    course_id = seed(client)
    use_models(client, FakeStructured({"study.grade": grade_all(met=True)}))
    mock = client.post(mocks(course_id), json={"timed": True, "minutes": 30}).json()
    mid = mock["mock_id"]
    answered = next(i for i in mock["items"] if i["form"] == "free_response")
    client.put(mocks(course_id, f"{mid}/answers/{answered['id']}"), data={"markdown": "mine"})
    view = client.post(mocks(course_id, f"{mid}/submit"), json={}).json()
    wait_grades(client)

    def awaiting():
        return client.get("/study/today").json()["courses"][0]["review_mock_ids"]

    assert awaiting() == [mid]
    aid = view["attempts"][answered["id"]]
    client.post(attempts(course_id, f"{aid}/self-mark"), json={"skip": True})
    assert awaiting() == []


def test_mapping_rejects_foreign_tags_and_mismatched_count():
    from lecturepilot.study.ingest.criterion_tags import mapping_request

    req = mapping_request("one task", ["A", "B"], {"a": "topic A", "b": "topic B"})
    for bad in (["a"], ["a", "c"]):
        with pytest.raises(ValueError):
            req.validate({"concept_ids": bad})
    assert req.validate({"concept_ids": ["b", "a"]})["concept_ids"] == ["b", "a"]


def test_delayed_performance_counts_timed_fresh_answers_once():
    from lecturepilot.study.views import delayed_performance

    s = Stream()
    s.attempt("first", "a1", T0 - 3 * DAY)
    s.attempt("correct", "a2", T0 - 2 * DAY)
    s.attempt("repeat", "a2", T0 - DAY)
    s.attempt("assisted", "a3", T0 - DAY, help_level="prompt")
    s.attempt("wrong", "a4", T0 - timedelta(minutes=30), met=(), unmet=("k1",))
    result = delayed_performance(data(s, standard_kb()).state)
    assert (result.passed, result.checked, result.answer_seconds) == (1, 2, 600)


def test_prerequisite_probe_streak_ignores_assisted_errors():
    s = Stream()
    for n in (1, 2):
        s.attempt(
            f"lesson{n}", f"a{n}", T0 - 3 * DAY + n * DAY, mode="lesson", met=(), unmet=("k1",)
        )
    assert data(s, standard_kb()).state.concepts["a"].failures_since_pass == 0


def test_second_mastery_check_observes_the_promised_24_hours():
    s = skip(Stream())
    s.attempt("l", "a1", T0)
    s.attempt("k", "a2", T0 + DAY)
    morning = T0 + DAY + timedelta(hours=20)
    p = plan_one(s, standard_kb(), course(EXAM), morning)
    assert not any("a" in e.concept_ids for e in p.entries + p.more)
    s.attempt("early", "a3", morning)
    assert (
        plan_input(s, standard_kb(), course(EXAM), morning + timedelta(minutes=10))
        .state.concepts["a"]
        .delayed_passes
        == 1
    )


def test_lesson_compares_confusable_methods_and_tutors_escalate():
    from lecturepilot.study_api.lessons import LessonInputs, lesson_call
    from lecturepilot.study_api.routes_tutor import INSTRUCTIONS
    from lecturepilot.study_api.voice_prompt import VOICE_POLICY

    c = concept("a", confusable_with=["b"])
    inputs = LessonInputs(c, "en", [], {}, [], "k", contrasts=["Convolution"])
    assert "Convolution" in lesson_call(inputs).context
    for policy in [INSTRUCTIONS, VOICE_POLICY]:
        assert "two unsuccessful" in policy
        assert "different example" in policy
