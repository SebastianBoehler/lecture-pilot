"""Grade only what was checked: an exact check settles only the criterion it proves, model
judgements need a location, unclear required evidence withholds credit, and an attempt binds
its rubric at issue."""

from lecturepilot.study.grading import GRADER_POLICY
from lecturepilot.study.ingest.rubric import criterion_id, rubric
from lecturepilot.study.items import Item, ItemPrivate, RubricCriterion
from lecturepilot.study.replay import replay
from lecturepilot.study_api.answers import StoredAnswer
from lecturepilot.study_api.grade_settle import deterministic, settle
from lecturepilot.study_api.grader import grade_call, graded_fields

from study_test_helpers import T0, Stream, concept, item, knowledge


def crit(cid, check, facet, required=True):
    return RubricCriterion(
        id=cid, text=f"text {cid}", points=1.0, check=check, facet=facet, required=required
    )


def make(iid, concepts, form, private, **extra):
    return Item(
        id=iid, revision=1, family_id=f"fam-{iid}", concept_ids=concepts, form=form,
        origin="exercise_sheet", est_minutes=5, stem=f"Stem {iid}", private=private, **extra,
    )  # fmt: skip


def physics(**extra):
    """Model choice (discriminate), set-up (apply) and the final number with a unit."""
    private = ItemPrivate(
        reference="REF",
        criteria=[
            crit("c-model", "reasoning", "discriminate"),
            crit("c-setup", "reasoning", "apply"),
            crit("c-result", "result", "apply"),
        ],
        criteria_source="reference",
        numeric_answer=12.5,
        answer_unit="m/s",
        **extra,
    )
    return make("p1", ["kin"], "numeric", private)


def test_a_lucky_number_without_derivation_earns_only_the_result_criterion():
    fields = deterministic(physics(), "a1", "standard", StoredAnswer(numeric="45 km/h"))
    outcomes = {v["id"]: v["outcome"] for v in fields["criteria_verdicts"]}
    assert outcomes == {"c-model": "unmet", "c-setup": "unmet", "c-result": "met"}
    assert fields["named_error"] == "No working shown" and fields["grader"] == "deterministic"


def test_a_correct_model_with_an_arithmetic_slip_keeps_the_model_criterion():
    answer = StoredAnswer(
        numeric="13.1 m/s", markdown="Uniform acceleration: v = a t, so v = 3*4.2"
    )
    settled = settle(physics(), "a1", "standard", answer)
    assert not settled.complete and settled.verdicts["c-result"]["outcome"] == "unmet"
    call = grade_call(physics(), answer, [], settled=settled)
    assert "Judge exactly: c-model, c-setup" in call.prompt
    output = call.validate(
        {
            "verdicts": [
                {"criterion_id": "c-model", "outcome": "met", "quote": "Uniform acceleration",
                 "region": None},
                {"criterion_id": "c-setup", "outcome": "met", "quote": "v = a t", "region": None},
            ],
            "named_error": None, "error_severity": None, "correction_hint": None,
            "uncertain": False,
        }
    )  # fmt: skip
    fields = graded_fields(output, "m", settled)
    outcomes = {v["id"]: (v["outcome"], v["basis"]) for v in fields["criteria_verdicts"]}
    assert outcomes == {
        "c-result": ("unmet", "deterministic"),
        "c-model": ("met", "quote"),
        "c-setup": ("met", "quote"),
    }
    assert fields["named_error"] == "Wrong numeric result"  # from the exact check


def test_units_and_dimensions_decide_the_result_criterion():
    def result(text):
        fields = settle(physics(), "a", "standard", StoredAnswer(numeric=text))
        return fields.verdicts["c-result"]["outcome"], fields.named_error

    assert result("12.5 m/s") == ("met", "No working shown")
    assert result("12.5") == ("unmet", "Missing unit")
    assert result("12.5 kg") == ("unmet", "Wrong unit")
    assert settle(physics(), "a", "standard", StoredAnswer(numeric="fast")) is None


def test_an_equivalent_final_expression_is_met_without_a_model():
    private = ItemPrivate(
        reference="REF",
        criteria=[crit("c-derivative", "result", "apply")],
        criteria_source="reference",
        answer_expression="2*x*exp(x^2)",
    )
    task = make("d1", ["chain"], "derivation", private)
    assert task.public_view().final_answer == "expression"

    def outcome(text):
        fields = deterministic(task, "a", "standard", StoredAnswer(numeric=text))
        return fields and fields["criteria_verdicts"][0]["outcome"]

    assert outcome("2x e^(x^2)") == "met"
    assert outcome("2x e^(x^2) + C?") is None  # unreadable: the rubric grader decides
    assert outcome("x e^(x^2)") == "unmet"


def test_a_legacy_multi_criterion_choice_is_no_longer_copied_to_every_criterion():
    legacy = item(
        "m1",
        ["a"],
        form="mcq",
        criteria=("k1", "k2"),
        choices=[{"id": "A", "text": "x"}, {"id": "B", "text": "y"}],
        private={"mcq_key": "A"},
    )
    assert deterministic(legacy, "a", "standard", StoredAnswer(choice="A")) is None
    single = legacy.model_copy(
        update={
            "private": legacy.private.model_copy(update={"criteria": legacy.private.criteria[:1]})
        }
    )
    assert deterministic(single, "a", "standard", StoredAnswer(choice="A")) is not None


def test_unclear_required_evidence_withholds_credit_but_keeps_decided_criteria():
    kb = knowledge([concept("a")], [item("i1", ["a"], criteria=("k1", "k2"))])
    stream = Stream()
    stream.attempt("x", "i1", T0, outcomes={"k1": "met", "k2": "unclear"})
    record = replay(stream.events, kb, T0.replace(hour=12)).attempt("x")
    assert record.outcome == "unverified" and record.unverified_reason == "unclear evidence"
    assert record.criterion_outcomes == {"k1": "met", "k2": "unclear"}


def test_a_criterion_the_task_never_asked_for_does_not_block_the_pass():
    kb = knowledge([concept("a")], [item("i1", ["a"], criteria=("k1", "k2"))])
    stream = Stream()
    stream.attempt("x", "i1", T0, outcomes={"k1": "met", "k2": "not_elicited"})
    stream.attempt(
        "y", "i1", T0.replace(hour=11), outcomes={"k1": "not_elicited", "k2": "not_elicited"}
    )
    state = replay(stream.events, kb, T0.replace(hour=12))
    assert state.attempt("x").outcome == "passed"
    assert state.attempt("y").outcome == "unverified"
    assert state.concepts["a"].state == "independent_once"


def test_an_unclear_criterion_never_disputes_a_self_mark():
    from lecturepilot.study.events import SelfMarked

    kb = knowledge([concept("a")], [item("i1", ["a"], criteria=("k1", "k2"))])
    stream = Stream()
    stream.attempt("x", "i1", T0, outcomes={"k1": "met", "k2": "unclear"}, finish=False)
    stream.add(
        SelfMarked, T0.replace(minute=20), "i1", 1, attempt_id="x", criteria_met=["k1", "k2"]
    )
    record = replay(stream.events, kb, T0.replace(hour=12)).attempt("x")
    assert record.unverified_reason == "unclear evidence"


def test_an_attempt_binds_its_rubric_at_issue():
    task = item("i1", ["a"])
    kb = knowledge([concept("a")], [task])
    stream = Stream()
    bound = {"criteria_digest": task.private.criteria_digest(), "grader_policy": GRADER_POLICY}
    stream.attempt("ok", "i1", T0, issue=bound)
    stale = {"criteria_digest": "0" * 32, "grader_policy": GRADER_POLICY}
    stream.attempt("old", "i1", T0.replace(hour=11), issue=stale)
    state = replay(stream.events, kb, T0.replace(hour=13))
    assert state.attempt("ok").outcome == "passed"
    assert state.attempt("old").unverified_reason == "rubric changed since issue"


def test_semantic_criterion_ids_and_checked_metadata():
    raw = [
        {"text": "Picks  the model", "points": 1, "check": "reasoning", "facet": "discriminate",
         "required": True},
        {"text": "Picks the  model", "points": 1, "check": "result", "facet": "transfer",
         "required": False},
    ]  # fmt: skip
    first = rubric(raw, "recall", ["a"], keyed=False)
    assert first[0].id == criterion_id("Picks the model", set())  # whitespace only
    assert first[1].id == first[0].id + "-2"
    # case is meaning in notation: 1 mW is not 1 MW
    assert criterion_id("Power is 1 mW", set()) != criterion_id("Power is 1 MW", set())
    assert [c.facet for c in first] == ["recall", "recall"]  # a recall form shows recall
    assert [c.check for c in first] == ["reasoning", "reasoning"]  # no key, no result
    assert [c.concept_id for c in first] == ["a", "a"] and not first[1].required
    assert rubric(raw, "numeric", ["a", "b"], keyed=True)[1].check == "result"
    assert rubric(raw, "numeric", ["a", "b"], keyed=True)[0].concept_id is None


def test_asks_working_flags_result_items_that_grade_more_than_the_result() -> None:
    from lecturepilot.study.items import RubricCriterion
    from study_test_helpers import item

    def with_criteria(form: str, *criteria: RubricCriterion):
        base = item("x", ["a"])  # the form's answer key does not matter here
        private = base.private.model_copy(update={"criteria": list(criteria)})
        return base.model_copy(update={"form": form, "private": private})

    result = RubricCriterion(id="r", text="result", points=1, check="result")
    working = RubricCriterion(id="w", text="setup", points=1, check="reasoning")
    optional = working.model_copy(update={"required": False})
    assert with_criteria("numeric", result, working).asks_working
    assert with_criteria("mcq", result, working).public_view().asks_working
    assert not with_criteria("numeric", result).asks_working
    assert not with_criteria("numeric", result, optional).asks_working
    assert not with_criteria("free_response", result, working).asks_working  # always written
    legacy = item("legacy", ["a"]).model_copy(update={"form": "numeric"})
    assert not legacy.asks_working  # one unchecked criterion


def test_the_item_wire_says_which_answer_field_to_show_and_whether_working_counts() -> None:
    from lecturepilot.study.ingest.records import MaterialsFile
    from lecturepilot.study_api.item_wire import attempt_item_view, bank_item_view

    task, materials = physics(), MaterialsFile()
    issued = attempt_item_view(task, "a1", "review", "standard", materials, show_sources=False)
    for view in (issued, bank_item_view(task, materials)):
        assert view.asks_working and view.final_answer == "number"
        assert "criteria" not in view.model_dump()  # the flag, never the rubric


def test_one_number_never_settles_two_result_criteria():
    """A velocity and a time criterion: the single numeric key cannot say which it proves."""
    private = ItemPrivate(
        reference="REF",
        criteria=[crit("c-velocity", "result", "apply"), crit("c-time", "result", "apply")],
        criteria_source="reference",
        numeric_answer=12.5,
        answer_unit="m/s",
    )
    task = make("two", ["kin"], "numeric", private)
    assert settle(task, "a", "standard", StoredAnswer(numeric="12.5 m/s")) is None
    assert deterministic(task, "a", "standard", StoredAnswer(numeric="12.5 m/s")) is None
