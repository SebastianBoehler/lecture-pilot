"""Every lesson is checked against its course pages before it is served; a lesson with a
critical problem is repaired once (stateless: the lesson plus the findings), and a finding
that does not quote the lesson is rejected."""

import pytest

from lecturepilot.study_api.lesson_review import review_call

from study_api_support import FakeStructured, seed, use_models
from test_study_lesson_routes import generate, lesson_output

WRONG = "The transform maps a signal to its spectrum."
FIXED = "The transform maps a time signal to its frequency spectrum."


def problem(quote=WRONG):
    return {"quote": quote, "problem": "Too loose.", "correction": "Say time to frequency."}


@pytest.fixture
def study(client):
    course_id = seed(client, sealed=True)

    def lesson(call):
        repaired = call.stage == "study.lesson-repair"
        return lesson_output(call, prose=FIXED if repaired else WRONG)

    fake = FakeStructured(
        {
            "study.lesson": lesson,
            "study.lesson-repair": lesson,
            "study.lesson-review": lambda call: {
                "problems": [] if FIXED in call.prompt else [problem()]
            },
        }
    )
    use_models(client, fake)
    return client, course_id, fake


def test_a_flagged_lesson_is_repaired_once_before_the_learner_sees_it(study):
    client, course_id, fake = study
    served = generate(client, course_id)
    assert served.status_code == 200 and FIXED in served.json()["markdown"]
    stages = [c.stage for c in fake.calls]
    assert stages == ["study.lesson", "study.lesson-review", "study.lesson-repair"]
    review, repair = fake.calls[1], fake.calls[2]
    assert review.tier == "review" and WRONG in review.prompt
    assert "lecture.pdf page 1 text" in review.context
    assert "SECRET" not in review.context + review.prompt and "exam-2025" not in review.context
    assert WRONG in repair.prompt and "Say time to frequency." in repair.prompt
    assert repair.context == fake.calls[0].context and repair.tier == "authoring"


def test_a_sound_lesson_is_served_as_written(study):
    client, course_id, fake = study
    fake.handlers["study.lesson-review"] = lambda call: {"problems": []}
    served = generate(client, course_id)
    assert WRONG in served.json()["markdown"]
    assert [c.stage for c in fake.calls] == ["study.lesson", "study.lesson-review"]


def test_a_failed_check_fails_the_generation(study):
    client, course_id, fake = study

    def down(call):
        raise RuntimeError("provider down")

    fake.handlers["study.lesson-review"] = down
    assert generate(client, course_id).status_code == 502


def test_findings_must_quote_the_lesson():
    from lecturepilot.study.knowledge import Concept
    from lecturepilot.study_api.lessons import Excerpt, LessonInputs

    concept = Concept(
        id="c", title="T", summary="", kind="concept", exam_weight=1.0, weight_basis="unknown"
    )
    inputs = LessonInputs(concept, "en", [Excerpt("d", 1, "a.pdf", "page")], {}, [], "r")
    check = review_call(inputs, "We use $P(A)=0.5$ here.").validate
    assert check({"problems": [problem("P(A)=0.5")]})["problems"]  # math delimiters aside
    with pytest.raises(ValueError):
        check({"problems": [problem("a sentence the lesson never had")]})
