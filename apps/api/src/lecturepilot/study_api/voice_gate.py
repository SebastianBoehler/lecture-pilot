"""Who may talk to the voice tutor, and when a running call must stop.

Opening uses the text tutor's gate (`tutor_gate.open_scope`): an issued, unanswered attempt
in scope needs `assisted: true`, and the help is recorded on the event log before the call
exists. Audio goes straight to the browser, so there is no restricted "listen-only" voice.
Voice adds two rules on top:

- Any open mock (timed or untimed, sealed or not) refuses voice, not only exam conditions.
- The unfinished attempts present when the gate passed are snapshotted under the same lock
  (`known`). Any other issued, uncommitted attempt in the course, e.g. one issued later in
  another tab, ends the call. So does committing the call's own unanswered attempt.

A running call is re-checked (`violation`) on every push-to-talk down and up, before every
`response.create`, before every tool call and every few seconds. Voice is formative:
nothing here writes evidence or grades.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import HTTPException

from lecturepilot.study_api.attempt_views import load
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.mock_store import all_mocks
from lecturepilot.study_api.store import read_json, write_json
from lecturepilot.study_api.tutor_gate import TutorScope, _binding, _unfinished, open_scope


@dataclass
class VoiceScope:
    tutor: TutorScope
    attempt_id: str | None
    concept_id: str | None
    unanswered: bool  # the bound attempt was not yet committed when the call opened
    known: set[str] = field(default_factory=set)  # unfinished attempts when the gate passed


class MockOpen(Conflict):
    def __init__(self, mock_id: str) -> None:
        super().__init__(
            "Voice is off while a mock exam is open. Submit or finish it first.", mock_id=mock_id
        )


def require_no_open_mock(store, course_id: str) -> None:
    """Refuse voice while any mock in the course is open (exam conditions or not)."""
    for mock in all_mocks(store.paths(course_id), strict=True):
        if not mock.closed:
            raise MockOpen(mock.mock_id)


def has_unanswered(store, course_id: str, concept_id: str) -> bool:
    data = load(store, course_id)
    return any(r.committed_at is None for r in _unfinished(data, {concept_id}, None))


def _reserve_history(store, course_id: str, scope: VoiceScope) -> None:
    """Write the (possibly empty) history file now, so a restart that reuses its id (e.g.
    the switch to assisted) passes the binding check before the first turn is saved."""
    path = store.paths(course_id).tutor_history(scope.tutor.history_id)
    if read_json(path) is None:
        binding = _binding(scope.attempt_id, scope.concept_id)
        write_json(path, {"binding": binding, "turns": []})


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
    with store.lock(course_id):  # reentrant: the gate, help records and snapshot are atomic
        require_no_open_mock(store, course_id)
        tutor = open_scope(
            store,
            course_id,
            attempt_id=attempt_id,
            concept_id=concept_id,
            history_id=history_id,
            assisted=assisted,
        )
        data = load(store, course_id)
        unanswered = attempt_id is not None and data.record(attempt_id).committed_at is None
        known = {r.attempt_id for r in _unfinished(data, None, attempt_id)}
        scope = VoiceScope(tutor, attempt_id, concept_id, unanswered, known)
        _reserve_history(store, course_id, scope)
        return scope


def violation(store, course_id: str, scope: VoiceScope) -> str | None:
    """Why a running call must end now, or None."""
    with store.lock(course_id):
        try:
            require_no_open_mock(store, course_id)
        except Conflict:
            return "exam_conditions"
        data = load(store, course_id)
    if scope.attempt_id is not None and scope.unanswered:
        if data.record(scope.attempt_id).committed_at is not None:
            return "answer_committed"
    for record in _unfinished(data, None, scope.attempt_id):
        if record.committed_at is None and record.attempt_id not in scope.known:
            return "attempt_started"
    return None
