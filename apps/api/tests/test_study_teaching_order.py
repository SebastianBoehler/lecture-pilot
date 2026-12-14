"""Start easy: the course's own teaching order, foundations first, easiest problem first."""

from __future__ import annotations

from datetime import date, timedelta

from lecturepilot.study.course_order import material_ranks, position, teaching_order
from lecturepilot.study.events import PlanOverridden
from lecturepilot.study.items import Anchor
from lecturepilot.study.knowledge import Material
from study_test_helpers import T0, Stream, concept, course, item, knowledge, plan_one

EXAM = date(2026, 12, 21)
DAY = timedelta(days=1)


def material(path: str, role: str = "script", sealed: bool = False) -> Material:
    return Material(
        path=path,
        digest=f"d-{path}",
        kind="pdf",
        role=role,
        role_source="model",
        sealed=sealed,
        page_count=40,
        pages_extracted=40,
        status="ready",
    )


def at(path: str, page: int) -> list[Anchor]:
    return [Anchor(material_digest=f"d-{path}", page=page)]


def test_course_order_follows_chapters_naturally_scripts_first_never_sealed() -> None:
    ranks = material_ranks(
        [
            material("Skript/Kapitel_10.pdf"),
            material("Folien/Intro.pdf", role="slides"),
            material("Skript/Kapitel_2.pdf"),
            material("Altklausuren/2025.pdf", role="script", sealed=True),
            material("Uebungen/Ex-01.pdf", role="exercise_sheet"),
        ]
    )
    assert sorted(ranks, key=ranks.get) == [
        "d-Skript/Kapitel_2.pdf",
        "d-Skript/Kapitel_10.pdf",
        "d-Folien/Intro.pdf",
    ]
    assert position([("d-Skript/Kapitel_10.pdf", 1), ("d-Skript/Kapitel_2.pdf", 9)], ranks) == (
        0,
        9,
    )
    assert position([("d-Altklausuren/2025.pdf", 1)], ranks) == (3, 0)  # untaught: last


def test_teaching_order_puts_prerequisites_before_earlier_positions() -> None:
    positions = {"interval": (0, 1), "estimator": (1, 5), "later": (0, 9)}
    order = teaching_order({"interval": ["estimator"]}, positions)
    assert order == ["later", "estimator", "interval"]  # later's (0, 9) beats estimator's (1, 5)
    assert teaching_order({"a": ["b"], "b": ["a"]}, {"a": (0, 1), "b": (0, 2)}) == ["a", "b"]


def lecture_kb(**item_extra):
    """Core: 'advanced' weighs most but is taught in chapter 6; 'basics' (chapter 2) comes
    first. Two light topics stay outside the core."""
    concepts = [
        concept("advanced", 3.0, anchors=at("Skript/Kapitel_6.pdf", 3)),
        concept("basics", 2.8, anchors=at("Skript/Kapitel_2.pdf", 1)),
        concept("middle", 2.9, anchors=at("Skript/Kapitel_4.pdf", 2)),
        concept("extra1", 0.8),
        concept("extra2", 0.8),
    ]
    names = ("advanced", "basics", "middle", "extra1", "extra2")
    items = [
        item(f"{c}{n}", [c], family=f"f{c}", est=4, **item_extra) for c in names for n in (1, 2, 3)
    ]
    materials = [material(f"Skript/Kapitel_{n}.pdf") for n in (2, 4, 6)]
    return knowledge(concepts, items, materials=materials)


def started() -> Stream:
    s = Stream()
    s.add(PlanOverridden, T0 - DAY, action="skip_placement")
    return s


def test_core_new_topics_follow_the_lecture_not_the_weight() -> None:
    result = plan_one(started(), lecture_kb(), course(EXAM), T0)
    learned = [e.concept_ids[0] for e in result.entries if e.kind == "learn"]
    assert learned[:3] == ["basics", "middle", "advanced"]


def test_a_new_topic_starts_with_its_easiest_authentic_problem() -> None:
    concepts = [concept("a", 1.0)]
    items = [
        item("a1", ["a"], family="fa", est=3, difficulty_hint="hard"),
        item("a2", ["a"], family="fa", est=6, difficulty_hint="easy"),
        item("a3", ["a"], family="fa", est=4, difficulty_hint="medium"),
        item("a4", ["a"], family="fa", est=2, difficulty_hint="easy", origin="generated"),
    ]
    result = plan_one(started(), knowledge(concepts, items), course(EXAM), T0)
    learn = next(e for e in result.entries if e.kind == "learn")
    assert learn.item_ids == ["a2"]  # authentic before generated, then easy before hard


def test_placement_checks_the_foundations_first() -> None:
    result = plan_one(Stream(), lecture_kb(), course(EXAM), T0)
    probes = [e.concept_ids[0] for e in result.entries if e.kind == "placement"]
    assert probes[:2] == ["basics", "middle"]


def test_a_placement_miss_leads_to_the_lesson_not_a_review() -> None:
    s = Stream()
    s.attempt("p1", "basics1", T0, mode="placement", met=None, unmet=("k1",), could_not_start=True)
    result = plan_one(s, lecture_kb(), course(EXAM), T0 + DAY)
    assert not [e for e in result.entries if e.kind == "review"]
    learn = [e.concept_ids[0] for e in result.entries if e.kind == "learn"]
    assert learn[0] == "basics"


def chain_kb():
    concepts = [concept("a", 1.0), concept("b", 1.0, prerequisites=["a"])]
    items = [item(f"{c}{n}", [c], family=f"f{c}{n}", est=4) for c in "ab" for n in (1, 2, 3)]
    return knowledge(concepts, items)


def test_a_corrected_failure_lets_the_learner_build_on_it_today() -> None:
    later = T0 + timedelta(hours=1)
    s = started()
    s.attempt("a1", "a1", T0, met=(), unmet=("k1",))  # failed, then corrected
    learned = [e.concept_ids for e in plan_one(s, chain_kb(), course(EXAM), later).entries]
    assert ["b"] in learned
    s = started()
    s.attempt("a1", "a1", T0, met=(), unmet=("k1",), finish=False)  # solution not seen yet
    learned = [e.concept_ids for e in plan_one(s, chain_kb(), course(EXAM), later).entries]
    assert ["b"] not in learned


def test_after_i_dont_know_and_the_solution_the_next_topic_opens_today() -> None:
    later = T0 + timedelta(hours=1)
    s = started()
    s.attempt("a1", "a1", T0, met=None, unmet=("k1",), could_not_start=True)
    result = plan_one(s, chain_kb(), course(EXAM), later)
    assert ["b"] in [e.concept_ids for e in result.entries]
    tomorrow = plan_one(s, chain_kb(), course(EXAM), T0 + DAY)
    assert any(e.kind == "review" and e.concept_ids == ["a"] for e in tomorrow.entries)


def test_a_first_problem_never_needs_a_topic_the_learner_has_not_met() -> None:
    """Independence must not open with the covariance of independent variables (untaught),
    nor with a derivation that builds on an earlier, unshown subquestion."""
    concepts = [concept("indep", 1.0), concept("cov", 1.0)]
    items = [
        item("x1", ["indep", "cov"], family="f1", est=1, difficulty_hint="easy"),
        item(
            "x2",
            ["indep"],
            family="f2",
            est=3,
            difficulty_hint="easy",
            stem="Leiten Sie daraus die Formel her!",
        ),  # fmt: skip
        item("x3", ["indep"], family="f3", est=4, difficulty_hint="medium"),
    ]
    result = plan_one(started(), knowledge(concepts, items), course(EXAM), T0)
    learn = next(e for e in result.entries if e.concept_ids == ["indep"])
    assert learn.item_ids == ["x3"]


def test_a_missed_placement_check_is_taught_before_anything_built_on_it_is_tested() -> None:
    concepts = [
        concept("space", 1.0),
        concept("joint", 1.0, prerequisites=["space"]),
        concept("cond", 1.0, prerequisites=["joint"]),
        concept("other", 1.0),
    ]
    items = [
        item(f"{c}{n}", [c], family=f"f{c}{n}", est=3)
        for c in ("space", "joint", "cond", "other")
        for n in (1, 2, 3)
    ]
    kb = knowledge(concepts, items)
    s = Stream()
    s.attempt("p1", "space1", T0, mode="placement", met=None, unmet=("k1",), could_not_start=True)
    result = plan_one(s, kb, course(EXAM), T0 + timedelta(minutes=5))
    probed = {e.concept_ids[0] for e in result.entries if e.kind == "placement"}
    assert not probed & {"joint", "cond"}
    first_new = next(e for e in result.entries if e.kind in ("learn", "placement"))
    assert first_new.kind == "learn" and first_new.concept_ids == ["space"]
