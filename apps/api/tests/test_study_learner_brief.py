"""Lessons and the tutor adapt to this learner: their own words and their evidence."""

import json
from types import SimpleNamespace

import pytest

from lecturepilot.study_api.learner_brief import attempt_evidence, learner_brief
from lecturepilot.study_api.store import StudyStore

from study_api_support import FakeStructured, FakeTutor, seed, use_models
from test_study_lesson_routes import generate, lesson_output, url

WISH = "I have never worked with integrals; explain them step by step first"


def last_lesson(fake):
    return [c for c in fake.calls if c.stage == "study.lesson"][-1]


@pytest.fixture
def study(client):
    course_id = seed(client, sealed=True)
    fake = FakeStructured({"study.lesson": lesson_output})
    use_models(client, fake)
    return client, course_id, fake


def test_the_lesson_prompt_carries_the_learner_after_the_shared_course_context(study):
    client, course_id, fake = study
    assert generate(client, course_id).status_code == 200
    call = last_lesson(fake)
    assert "About this learner" not in call.context  # shared, cacheable course context
    assert "Practice so far: none" in call.prompt
    assert "This topic: not practised yet." in call.prompt
    assert call.prompt.endswith("Write the lesson.")


def test_a_rewrite_request_reaches_the_lesson_and_later_lessons_remember_it(study):
    client, course_id, fake = study
    generate(client, course_id)
    body = {"request": WISH, "remember": True}
    assert client.post(url(course_id, tail="regenerate"), json=body).status_code == 202
    client.portal.call(client.app.state.study.lessons.wait)
    assert client.get(url(course_id)).status_code == 200
    prompt = last_lesson(fake).prompt
    assert f"What the learner asked for in this version: {WISH}" in prompt
    assert f"In their own words:\n- {WISH}" in prompt
    # A later rewrite still knows it as a note; the wish itself was for one version.
    client.post(url(course_id, tail="regenerate"))
    client.portal.call(client.app.state.study.lessons.wait)
    later = last_lesson(fake).prompt
    assert WISH in later and "What the learner asked for" not in later
    # Every other topic's brief carries it too, with what that topic builds on.
    store = StudyStore(client.app.state.layout, "local-owner", "test")
    conv = store.require_snapshot(course_id).concept("c-conv")
    other = learner_brief(store, course_id, conv)
    assert WISH in other and "Builds on Fourier transform: not practised yet." in other


def test_a_rewrite_without_remember_keeps_no_note(study):
    client, course_id, fake = study
    generate(client, course_id)
    client.post(url(course_id, tail="regenerate"), json={"request": WISH})
    client.portal.call(client.app.state.study.lessons.wait)
    assert WISH in last_lesson(fake).prompt
    client.post(url(course_id, tail="regenerate"))
    client.portal.call(client.app.state.study.lessons.wait)
    assert WISH not in last_lesson(fake).prompt


class RememberingTutor(FakeTutor):
    async def stream(self, call):
        self.calls.append(call)
        saved = json.loads(call.tools.run("remember_learner", {"note": "Has not done integrals"}))
        refused = json.loads(call.tools.run("remember_learner", {"note": "x"}))
        self.results = (saved, refused)
        yield {"type": "final", "text": self.reply}


def test_the_tutor_saves_what_the_learner_says_and_sees_it_next_time(client):
    course_id = seed(client, sealed=True)
    tutor = RememberingTutor()
    use_models(client, FakeStructured(), tutor)
    ask = {"message": "I never had integrals.", "concept_id": "c-ft"}
    stream = client.post(f"/courses/{course_id}/study/tutor/stream", json=ask)
    assert stream.status_code == 200, stream.text
    saved, refused = tutor.results
    assert saved["saved"] is True and "error" in refused
    assert "Has not done integrals" not in tutor.calls[0].private_context
    client.post(f"/courses/{course_id}/study/tutor/stream", json=ask)
    second = tutor.calls[1]
    assert "In their own words:\n- Has not done integrals" in second.private_context
    assert "Has not done integrals" not in second.context  # learner text stays uncached


def test_the_brief_names_only_verified_mistakes_the_learner_has_seen(client, monkeypatch):
    course_id = seed(client, sealed=True)
    store = StudyStore(client.app.state.layout, "local-owner", "test")

    def attempt(error, *, verified=True, revealed=True, stuck=False):
        return SimpleNamespace(
            concept_ids=["c-ft"], named_error=error, error_severity="major", verified=verified,
            revealed=revealed, could_not_start=stuck,
        )  # fmt: skip

    attempts = [
        attempt("Forgot the weights"),
        attempt("Disputed slip", verified=False),
        attempt("Not yet shown", revealed=False),
        attempt(None, stuck=True),
    ]
    fake = SimpleNamespace(concepts={}, committed=lambda: attempts)
    monkeypatch.setattr(store, "state", lambda course_id: fake)
    brief = learner_brief(store, course_id, store.require_snapshot(course_id).concept("c-ft"))
    assert "Recent mistakes on this topic: Forgot the weights (major)." in brief
    assert "Disputed slip" not in brief and "Not yet shown" not in brief
    assert "Could not start 1 problem(s) on this topic." in brief


def _view(**grade):
    criteria = [SimpleNamespace(id=c, text=f"Criterion {c}") for c in ("a", "b", "c", "d")]
    verdicts = [
        SimpleNamespace(criterion_id=c, outcome=o)
        for c, o in zip("abcd", ("met", "unmet", "unclear", "not_elicited"), strict=True)
    ]
    base = {"withheld": False, "status": "done", "verified": True, "verdicts": verdicts}
    return SimpleNamespace(
        help_used=["hint"],
        confidence=4,
        reveal=SimpleNamespace(criteria=criteria),
        grade=SimpleNamespace(
            **{**base, "named_error": "sign slip", "error_severity": "minor", **grade}
        ),
        correction=SimpleNamespace(success=False),
    )


def test_attempt_evidence_separates_missed_unclear_and_unshown_criteria():
    lines = attempt_evidence(_view())
    assert lines == [
        "Help used before answering: hint.",
        "Confidence before feedback: 4/4 (sure).",
        "Missed: Criterion b.",
        "Unclear in the answer: Criterion c.",
        "Not shown in the answer: Criterion d.",
        "Named error: sign slip (minor)",
        "Their correction attempt did not fix it yet.",
    ]
    unsettled = attempt_evidence(_view(verified=False))
    assert any("not settled" in line for line in unsettled)
    withheld = attempt_evidence(_view(withheld=True))
    assert not any("Criterion" in line or "sign slip" in line for line in withheld)


def test_a_lesson_prefers_checks_on_failed_skills_after_the_cache_boundary():
    from lecturepilot.study_api.lessons import LessonInputs, _context, _prompt

    inputs = LessonInputs(
        concept=SimpleNamespace(title="T", kind="method", summary="S"),
        language="en",
        excerpts=[],
        candidates={},
        guarded=[],
        revision="r",
        focus=("item-recall",),
    )
    assert "Prefer these checks; they test skills this learner failed: item-recall." in _prompt(
        inputs
    )
    assert "item-recall" not in _context(inputs)
