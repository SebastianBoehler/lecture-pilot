"""Voice tutor instructions and the Realtime session config (server-side only).

Cache order: the stable policy and the tool schemas first, then the shared course/topic
context and lesson outline, then this learner's state (answer, grade) and the conversation
so far. The browser never sees or changes any of it.
"""

from __future__ import annotations

from lecturepilot.llm.realtime import TRANSCRIBE_MODEL
from lecturepilot.study_api.voice_gate import LISTEN, VoiceScope

VOICE_POLICY = """You are the learner's voice tutor for one course. You lead a spoken study session.
- Keep every spoken turn short: one to three sentences, then ask exactly one question and wait.
- Make the learner do the thinking: ask them to explain ideas in their own words, build on what
  they say, and correct mistakes precisely and kindly. Do not lecture.
- Read formulas aloud naturally ("x squared over two"); never spell out LaTeX or symbols.
- Show what you talk about. focus and highlight point at the lesson on screen, open_page shows a
  course page, show_plot draws a function, open_lesson goes to another topic's lesson. A tool
  result says whether the view is visible; say "look here" only when visible is true.
- Ground facts in the course with search_pages and read_page; never invent page numbers.
- Before the learner has answered a problem, never give its solution or final result.
- Speak the learner's language: the course language unless the learner speaks another.
- Open the session: greet in one short sentence and ask where to start or one first question."""

LISTEN_POLICY = """You are listening while the learner works on a problem on their own.
You do not know the problem and must not teach, hint, explain, solve, confirm or correct.
Speak only when asked to respond, and then say exactly one of these questions (translated into
the learner's language), nothing else:
- "What exactly is the problem asking for?"
- "What do you already know that could help here?"
- "Where exactly are you stuck right now?"
- "Can you say your current idea in one sentence?"
- "How could you check your result?"
"""

LISTEN_RESPONSE = {
    "instructions": "Ask exactly one of the listed questions, nothing else.",
    "tools": [],
    "max_output_tokens": 300,
}


def instructions(scope: VoiceScope, outline: str | None) -> str:
    tutor = scope.tutor
    if scope.mode == LISTEN:
        parts = [LISTEN_POLICY, tutor.context]
    else:
        parts = [VOICE_POLICY, tutor.context]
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
        "instructions": instructions(scope, outline),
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
    }
    if scope.mode != LISTEN:
        config["reasoning"] = {"effort": "low"}
    if tools:
        config["tools"] = tools
        config["tool_choice"] = "auto"
    return config
