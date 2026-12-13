"""Who may talk to the voice tutor, and when a running call must stop.

Audio goes straight to the browser and the learner can switch screens mid-call, so the voice
gate is course-wide and stricter than the text tutor's (`tutor_gate.open_scope`):

- Any open mock (timed or untimed, sealed or not) refuses voice.
- Any answer in the course between commit and reveal refuses voice (409 `code`
  `confidence_required` / `reveal_required`, like the text tutor).
- Every issued, uncommitted attempt in the course needs an explicit assisted opt-in, checked
  under the gate lock against the open set at creation time: `assisted_attempts` lists
  them. Otherwise 409 with `attempt_ids` (all of them) and nothing is recorded.
  `assisted: true` covers the call's own attempt only, never others on its topic, so an
  attempt issued after the consent was shown always needs a fresh one. Each opt-in
  is recorded as tutor help on the event log before the call is created.

The unfinished attempts present when the gate passed are snapshotted under the same lock
(`known`). A running call is re-checked (`violation`) on every push-to-talk down and up,
before every `response.create`, before every tool call and every few seconds: an open mock
ends it (`exam_conditions`), so does any committed, unrevealed answer (`answer_committed`)
and any uncommitted attempt not in `known` (`attempt_started`). Voice is formative: nothing
here writes evidence or grades.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fastapi import HTTPException

from lecturepilot.study_api.attempt_views import load
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.mock_store import all_mocks
from lecturepilot.study_api.store import read_json, write_json
from lecturepilot.study_api.set_guard import require_released
from lecturepilot.study_api.tutor_gate import (
    TutorScope,
    _binding,
    _record_tutor,
    _require_revealed,
    _unfinished,
    open_scope,
)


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


class NeedsOptIn(Conflict):
    def __init__(self, attempt_ids: list[str]) -> None:
        super().__init__(
            "Talking to the tutor now counts as help on every unanswered problem in this course.",
            attempt_id=attempt_ids[0],
            attempt_ids=attempt_ids,
        )


def _opt_ins(data, attempt_id, concept_id, assisted: bool, listed: set[str]) -> list[str]:
    """Course-wide check before anything is recorded. Returns the unanswered attempts outside
    the text-tutor scope, whose help this gate records itself."""
    if attempt_id is not None:
        data.record(attempt_id)  # 404 first for an unknown attempt
    open_now = _unfinished(data, None, None)
    for record in open_now:
        if record.committed_at is not None and record.attempt_id != attempt_id:
            _require_revealed(record)
    concepts = {concept_id} if concept_id else set()
    if attempt_id is not None:
        concepts |= set(data.record(attempt_id).concept_ids)
    scoped = {
        r.attempt_id
        for r in open_now
        if r.attempt_id == attempt_id or concepts & set(r.concept_ids)
    }
    unanswered = sorted(r.attempt_id for r in open_now if r.committed_at is None)
    covered = listed | ({attempt_id} if assisted and attempt_id else set())
    if any(a not in covered for a in unanswered):
        raise NeedsOptIn(unanswered)
    return [a for a in unanswered if a not in scoped]


def open_voice_scope(
    store,
    course_id: str,
    *,
    attempt_id: str | None,
    concept_id: str | None,
    history_id: str | None,
    assisted: bool,
    assisted_attempts: list[str] = (),
) -> VoiceScope:
    if (attempt_id is None) == (concept_id is None):
        raise HTTPException(422, "Give exactly one of attempt_id or concept_id.")
    with store.lock(course_id):  # reentrant: the gate, help records and snapshot are atomic
        require_no_open_mock(store, course_id)
        if attempt_id is not None:
            require_released(store, course_id, attempt_id)
        data = load(store, course_id)
        outside = _opt_ins(data, attempt_id, concept_id, assisted, set(assisted_attempts))
        tutor = open_scope(
            store,
            course_id,
            attempt_id=attempt_id,
            concept_id=concept_id,
            history_id=history_id,
            assisted=True,  # _opt_ins passed: every open attempt in the course was consented
        )
        for other in outside:  # after the scope's own checks passed: one atomic opt-in
            _record_tutor(store, course_id, data, other)
        data = load(store, course_id)
        unanswered = attempt_id is not None and data.record(attempt_id).committed_at is None
        known = {r.attempt_id for r in _unfinished(data, None, None)}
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
    unfinished = _unfinished(data, None, None)
    if any(r.committed_at is not None for r in unfinished):
        return "answer_committed"  # reported first when both happen at once
    if any(r.attempt_id not in scope.known for r in unfinished):
        return "attempt_started"
    return None
