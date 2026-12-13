"""Who may talk to the voice tutor, in which mode, and when a running call must stop.

Opening uses the text tutor's gate (`tutor_gate.open_scope`), with one addition: an issued,
unanswered attempt without `assisted` opens a **listen-only** call. That call gets no problem
text, no tools and no canvas; the tutor may only ask generic, server-approved questions, and
no help is recorded. A running call is re-checked every few seconds (`violation`) and ends
when exam conditions start, its unanswered attempt is committed, or a new unanswered attempt
appears on a watched concept. Voice is formative: nothing here writes evidence or grades.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import HTTPException

from lecturepilot.study_api.attempt_views import load
from lecturepilot.study_api.mock_store import ExamConditions, require_no_exam_conditions
from lecturepilot.study_api.set_guard import require_released
from lecturepilot.study_api.tutor_gate import TutorScope, _history, _unfinished, open_scope

LISTEN = "listen"
TUTOR = "tutor"


@dataclass
class VoiceScope:
    mode: str  # LISTEN | TUTOR
    tutor: TutorScope
    attempt_id: str | None
    concept_id: str | None
    unanswered: bool  # the bound attempt was not yet committed when the call opened
    watched: set[str] = field(default_factory=set)  # concepts whose new attempts end the call
    known: set[str] = field(default_factory=set)  # unfinished attempts present at the start


def has_unanswered(store, course_id: str, concept_id: str) -> bool:
    data = load(store, course_id)
    return any(r.committed_at is None for r in _unfinished(data, {concept_id}, None))


def _listen_scope(store, course_id: str, attempt_id: str, history_id: str | None) -> TutorScope:
    with store.lock(course_id):
        require_no_exam_conditions(store, course_id, "Voice")
        binding = {"attempt_id": attempt_id, "concept_id": None}
        history_id, history = _history(store, course_id, history_id, binding)
        course = store.course(course_id)
        header = f"Course: {course.title} (language: {course.language})"
        return TutorScope(history_id, history, header)


def open_voice_scope(
    store,
    course_id: str,
    *,
    attempt_id: str | None,
    concept_id: str | None,
    history_id: str | None,
    assisted: bool,
) -> VoiceScope:
    if (attempt_id is None) == (concept_id is None):
        raise HTTPException(422, "Give exactly one of attempt_id or concept_id.")
    data = load(store, course_id)
    unanswered = False
    watched: set[str] = set()
    if attempt_id is not None:
        record = data.record(attempt_id)
        unanswered = record.committed_at is None
        watched = set(record.concept_ids)
        if unanswered and not assisted:
            require_released(store, course_id, attempt_id)
            tutor = _listen_scope(store, course_id, attempt_id, history_id)
            known = {r.attempt_id for r in _unfinished(data, watched, attempt_id)}
            return VoiceScope(LISTEN, tutor, attempt_id, None, True, watched, known)
    else:
        watched = {concept_id}
    tutor = open_scope(
        store,
        course_id,
        attempt_id=attempt_id,
        concept_id=concept_id,
        history_id=history_id,
        assisted=assisted,
    )
    known = {r.attempt_id for r in _unfinished(load(store, course_id), watched, attempt_id)}
    return VoiceScope(TUTOR, tutor, attempt_id, concept_id, unanswered, watched, known)


def violation(store, course_id: str, scope: VoiceScope) -> str | None:
    """Why a running call must end now, or None."""
    try:
        require_no_exam_conditions(store, course_id, "Voice")
    except ExamConditions:
        return "exam_conditions"
    data = load(store, course_id)
    if scope.attempt_id is not None and scope.unanswered:
        if data.record(scope.attempt_id).committed_at is not None:
            return "answer_committed"
    for record in _unfinished(data, scope.watched, scope.attempt_id):
        if record.committed_at is None and record.attempt_id not in scope.known:
            return "attempt_started"
    return None
