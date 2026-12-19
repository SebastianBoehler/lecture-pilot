"""Help adapts to the learner: hints are pitched to their notes and failed skills (cached per
learner context, still leak-checked), and a worked example shows the skill they missed."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from study_api_support import snapshot
from test_study_attempt_routes import start, study, url  # noqa: F401 (fixture)
from test_study_facet_credit import NOW, T0, bound, crit, faceted

from lecturepilot.study.replay import replay
from lecturepilot.study_api.help_content import choose_sibling, hint_call
from lecturepilot.study_api.learner_brief import remember
from lecturepilot.study_api.store import StudyStore, write_json
from study_test_helpers import Stream, concept, knowledge

NOTE = "Has never worked with integrals before"


@pytest.mark.parametrize(
    ("stem", "echo"),
    [
        (
            "Wie ist eine ereignistreue Simulation definiert?",
            "Was bedeutet es, dass eine Simulation ereignistreu ist?",
        ),
        ("Define entropy.", "What does entropy mean?"),
        ("Calculate the mean.", "**Calculate the mean**!"),
    ],
)
def test_hints_reject_reworded_questions_and_repeated_cues(stem, echo):
    item = snapshot("course")[0].items[0].model_copy(update={"stem": stem})
    validate = hint_call(item).validate
    pair = {
        "prompt": "Wann ändert sich die Länge einer Schlange vor einer Kasse?",
        "cue": "Markiere die Ankünfte und Abgänge auf einer Zeitachse.",
    }
    assert validate(pair) == pair
    for level in pair:
        with pytest.raises(ValueError, match=level):
            validate({**pair, level: echo})
    with pytest.raises(ValueError, match="cue"):
        validate({**pair, "cue": pair["prompt"].upper()})


def test_legacy_hints_are_replaced_with_course_grounded_hints(study):  # noqa: F811
    client, course_id, fake = study
    aid = start(client, course_id, "fr-one")["attempt_id"]
    store = StudyStore(client.app.state.layout, "local-owner", "test")
    cache = store.paths(course_id).hint_cache("fr-one", 1)
    write_json(cache, {"prompt": "Old prompt", "cue": "Old cue"})
    path = url(course_id, aid, "help")
    cue = client.post(path, json={"level": "cue"}).json()
    assert cue["content_markdown"] == "Think of symmetry."
    client.post(path, json={"level": "prompt"})
    (call,) = [c for c in fake.calls if c.stage == "study.hint"]
    assert "Transform a signal" in call.context
    with pytest.raises(ValueError, match="prompt"):
        call.validate({"prompt": "Transform a signal.", "cue": "Think of symmetry."})


def test_a_worked_example_shows_the_skill_the_learner_missed() -> None:
    tried = faceted("p1", ["a"], [crit("r1", "recall"), crit("a1", "apply")], family="f")
    recall = faceted("s-recall", ["a"], [crit("r2", "recall")], family="f")
    apply = faceted("s-apply", ["a"], [crit("a2", "apply")], family="f")
    spare = faceted("s-spare", ["a"], [crit("a3", "apply")], family="f")
    kb = knowledge([concept("a")], [tried, recall, apply, spare])
    s = Stream()
    s.attempt("t1", "p1", T0, issue=bound(tried), outcomes={"r1": "unmet", "a1": "met"})
    data = SimpleNamespace(state=replay(s.events, kb, NOW), snapshot=kb)
    assert choose_sibling(data, tried).id == "s-apply"  # the id order without a weakness
    weak = frozenset(data.state.weak_facets(["a"]))
    assert weak == {"recall"}
    assert choose_sibling(data, tried, weak).id == "s-recall"


def test_hints_are_pitched_to_the_learner_and_cached_per_context(study):  # noqa: F811
    client, course_id, fake = study
    hints = lambda: [c for c in fake.calls if c.stage == "study.hint"]  # noqa: E731
    first = start(client, course_id, "fr-one")["attempt_id"]
    client.post(url(course_id, first, "help"), json={"level": "prompt"})
    assert "About this learner" not in hints()[0].prompt
    store = StudyStore(client.app.state.layout, "local-owner", "test")
    remember(store, course_id, NOTE, "tutor")
    client.post(url(course_id, first, "help"), json={"level": "cue"})
    assert len(hints()) == 2  # a new learner context writes new hints
    call = hints()[1]
    assert NOTE in call.prompt and NOTE not in call.context and NOTE not in call.instructions
    client.post(url(course_id, first, "help"), json={"level": "prompt"})
    assert len(hints()) == 2  # the same context reuses them
    cache = store.paths(course_id).hint_cache("fr-one", 1).parent
    assert len(list(cache.glob("fr-one@*~*.json"))) == 1
