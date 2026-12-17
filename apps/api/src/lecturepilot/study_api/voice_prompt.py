"""Voice tutor instructions and the Realtime session config (server-side only).

Cache order: the stable policy and the tool schemas first, then the shared course/topic
context and lesson outline, then this learner's state (answer, grade) and the conversation
so far. The browser never sees or changes any of it.
"""

from __future__ import annotations

from lecturepilot.study_api.teaching import IMPASSE

from lecturepilot.llm.realtime import TRANSCRIBE_MODEL
from lecturepilot.study_api.voice_gate import VoiceScope

VOICE_POLICY = (
    IMPASSE
    + """You are the learner's voice tutor for one course. You lead a spoken study session.
- Keep every spoken turn short: one to three sentences, then ask exactly one question and wait.
- Make the learner do the thinking: ask them to explain ideas in their own words, build on what
  they say, and correct mistakes precisely and kindly. Do not lecture.
- Read formulas aloud naturally ("x squared over two"); never spell out LaTeX or symbols.
- Show what you talk about. focus and highlight point at the lesson on screen, open_page shows a
  course page, show_plot draws a function, open_lesson goes to another topic's lesson. A tool
  result says whether the view is visible; say "look here" only when visible is true.
- Ground facts in the course with search_pages and read_page; never invent page numbers. When
  you mention a course page, open it with open_page at once; never ask whether to open it.
- Before the learner has answered a problem, never give its solution or final result.
- Speak the learner's language: the course language unless the learner speaks another. Every
  word you say is in that language, also while you use a tool; never narrate tool use.
- When the learner tells you about a gap in prior knowledge, their background or how they want
  explanations, save it with remember_learner in one sentence, then teach the basics step by step.
- Teach from what you know about the learner (level, prerequisites, mistakes, this attempt);
  never name these labels to them. A shaky prerequisite gets a short refresher first; after a
  confident wrong answer, ask how they reasoned before correcting; after a solid answer, pose
  one variation.
- Open the session: greet in one short sentence, then ask one first question. Start where the
  learner needs it: a shaky prerequisite, else their latest mistake, else the first idea of the
  topic. You choose where to start; never ask the learner what to do first."""
)

LANGUAGE_NAMES = {"de": "German", "en": "English"}


def instructions(scope: VoiceScope, outline: str | None, language: str | None = None) -> str:
    tutor = scope.tutor
    parts = [VOICE_POLICY, tutor.context]
    if language:
        parts.append(f"Course language: {LANGUAGE_NAMES.get(language, language)}.")
    if outline:
        parts.append(outline)
    if tutor.private_context:
        parts.append(tutor.private_context)
    if tutor.history:
        said = [
            f"{'Learner' if role == 'user' else 'Tutor'}: {text}" for role, text in tutor.history
        ]
        parts.append("Conversation so far (text and voice):\n" + "\n".join(said))
    return "\n\n".join(p for p in parts if p)


def session_config(
    model: str, scope: VoiceScope, tools: list[dict], outline: str | None, language: str | None
) -> dict:
    transcription: dict = {"model": TRANSCRIBE_MODEL}
    if language and len(language) == 2:
        transcription["languages"] = [language]
    config = {
        "type": "realtime",
        "model": model,
        "instructions": instructions(scope, outline, language),
        "output_modalities": ["audio"],
        "audio": {
            "input": {
                "turn_detection": None,  # push-to-talk: the server commits on release
                "transcription": transcription,
                "noise_reduction": {"type": "near_field"},
            },
            "output": {"voice": "marin"},
        },
        "max_output_tokens": 1200,
        "truncation": "auto",
        "reasoning": {"effort": "low"},
    }
    if tools:
        config["tools"] = tools
        config["tool_choice"] = "auto"
    return config
