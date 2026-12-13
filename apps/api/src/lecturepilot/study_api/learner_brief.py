"""What lessons and the tutor know about this learner, so they pitch depth to them.

Two sources: what the learner said about themselves (profile background, global and course
notes, including notes the tutor saved at their request with `remember_learner`) and what the
evidence shows (the topic's and its prerequisites' evidence states, recent named errors on the
topic). Labels come from evidence states only. The brief is learner-specific, so it goes after
the prompt-cache boundary, and it is never logged.
"""

from __future__ import annotations

from lecturepilot.learner.user_memory import UserMemoryStore
from lecturepilot.study.knowledge import Concept
from lecturepilot.study_api.store import StudyStore

NOTES_CHARS = 1_200  # notes only; background and interests have their own room
PROFILE_CHARS = 240
NOTE_MIN, NOTE_MAX = 3, 240
ERRORS = 3
STATE_WORDS = {
    "untested": "not practised yet",
    "needs_work": "needs work (recent attempts failed or were partial)",
    "supported": "solved only with help, or only on problems seen before",
    "independent_once": "solved alone once",
    "demonstrated_after_delay": "solid (solved alone on separate days)",
    "relearning": "was solid, then failed again",
}


def learner_notes(store: StudyStore, course_id: str) -> str:
    """The learner's own words (statements, not evidence): profile background and example
    interests, then notes with the newest kept when they run long."""
    context = UserMemoryStore(store.layout).read_context(store.user_id, course_id)
    lines: list[str] = []
    for key, label in (("background", "Background"), ("example_interests", "Likes examples")):
        value = " ".join(str(context.preferences.get(key) or "").split())[:PROFILE_CHARS]
        if value:
            lines.append(f"- {label}: {value}")
    notes = [
        f"- {line.strip().lstrip('- ')}"
        for text in (context.global_notes, context.course_notes)
        for line in text.splitlines()
        if line.strip()
    ]
    kept: list[str] = []
    for note in reversed(notes):  # newest last in the file; keep the newest that fit
        if sum(len(n) + 1 for n in kept) + len(note) > NOTES_CHARS:
            break
        kept.insert(0, note)
    return "\n".join(lines + kept)


def remember(store: StudyStore, course_id: str, note: str, source: str) -> None:
    """Save one sentence about the learner as a course note (ValueError if empty or long)."""
    note = " ".join(str(note).split())
    if not NOTE_MIN <= len(note) <= NOTE_MAX:
        raise ValueError(f"A note is {NOTE_MIN} to {NOTE_MAX} characters.")
    UserMemoryStore(store.layout).remember(
        user_id=store.user_id, course_id=course_id, lecture_id=source, note=note, scope="course"
    )


def learner_brief(store: StudyStore, course_id: str, concept: Concept) -> str:
    """Notes plus the evidence on this topic and what it builds on, as prompt text."""
    state = store.state(course_id)
    snapshot = store.require_snapshot(course_id)
    titles = {c.id: c.title for c in snapshot.concepts}

    def level(concept_id: str) -> str:
        track = state.concepts.get(concept_id)
        return STATE_WORDS[track.state if track else "untested"]

    lines = ["About this learner (pitch depth and pace to this; never mention this list):"]
    notes = learner_notes(store, course_id)
    lines.append("In their own words:\n" + notes if notes else "In their own words: nothing yet.")
    committed = state.committed()
    if not committed:
        lines.append("Practice so far: none in this course; assume prerequisites may be rusty.")
    lines.append(f"This topic: {level(concept.id)}.")
    for ref in concept.prerequisites:
        lines.append(f"Builds on {titles.get(ref, ref)}: {level(ref)}.")
    mine = [a for a in reversed(committed) if concept.id in a.concept_ids]  # newest first
    errors = [  # verified grades the learner has seen; a disputed or pending one says nothing
        f"{a.named_error} ({a.error_severity})" if a.error_severity else a.named_error
        for a in mine
        if a.verified and a.revealed and a.named_error
    ]
    if errors:
        lines.append("Recent mistakes on this topic: " + "; ".join(errors[:ERRORS]) + ".")
    stuck = sum(a.could_not_start for a in mine)
    if stuck:
        lines.append(f"Could not start {stuck} problem(s) on this topic.")
    return "\n".join(lines)
