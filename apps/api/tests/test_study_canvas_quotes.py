"""Highlight quotes match only text the learner sees: rendered math is not text on screen."""

from lecturepilot.study_api.canvas_lesson import LessonTarget, count_quote
from lecturepilot.study_api.voice_prompt import VOICE_POLICY, instructions

TEXT = (
    "Die VF ist **monoton nicht fallend**. Für $t_1 < t_2$ gilt daher $A(t_1) \\le A(t_2)$. "
    "Außerdem gilt \\(A(-\\infty) = 0\\)."
)
TARGET = LessonTarget("section-1", "section", "Definition", TEXT)


def test_quotes_of_plain_words_match_once():
    assert count_quote(TARGET, "monoton nicht fallend") == 1
    assert count_quote(TARGET, "Die VF ist monoton") == 1


def test_quotes_with_or_across_math_never_match():
    assert count_quote(TARGET, "Für $t_1 < t_2$ gilt") == 0
    assert count_quote(TARGET, "t_1 < t_2 gilt daher") == 0  # TeX that the screen renders
    assert count_quote(TARGET, "Für gilt daher") == 0  # runs across a formula
    assert count_quote(TARGET, "A(-\\infty) = 0") == 0


class _Tutor:
    context = "Course: Modellierung"
    private_context = ""
    history: list = []


class _Scope:
    tutor = _Tutor()


def test_voice_tutor_leads_and_speaks_the_course_language():
    assert "never ask the learner what to do first" in VOICE_POLICY
    assert "ask where to start" not in VOICE_POLICY
    assert "Course language: German." in instructions(_Scope(), None, "de")
