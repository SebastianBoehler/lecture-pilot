"""Who may ask the tutor what, and what the tutor may see (sync; worker threads).

- During exam conditions in the course: refused (409 `mock_id`).
- An attempt that belongs to an open mock or worksheet: refused (409 with the set id).
- An `issued` attempt: only with `assisted: true`, recorded as `help_opened(tutor)` first
  (and once in the attempt's `help` list, without content: the chat is the content).
- A `committed` attempt: refused until the reveal (409 `confidence_required`, then
  `reveal_required`).
- Every other unfinished attempt on the scope's concepts (the attempt's and the requested
  concept's; the whole course for an unscoped chat), set attempts included: an answered
  one must be revealed first, an unanswered one needs `assisted: true` and is recorded as
  help; else 409 with its `attempt_id`.
- History files are bound to the attempt or concept they were created for, checked first:
  a refused request records no help.

The context holds the public stem before commit; the reference, criteria, the learner's
answer and grade only after the reveal. Sealed material never enters it.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException

from lecturepilot.study.events import HelpOpened
from lecturepilot.study_api.answer_text import describe_answer
from lecturepilot.study_api.attempt_meta import ServedHelp, read_meta, update_meta
from lecturepilot.study_api.attempt_views import attempt_view, load
from lecturepilot.study_api.attempts import require_confidence
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.mock_store import require_no_exam_conditions
from lecturepilot.study_api.set_guard import require_released
from lecturepilot.study_api.learner_brief import attempt_evidence, learner_brief, learner_notes
from lecturepilot.study_api.store import StudyStore, new_id, now, read_json, write_json

MAX_TURNS = 20


@dataclass
class TutorScope:
    history_id: str
    history: list[tuple[str, str]]
    context: str  # shared by every learner of the problem or topic (cached)
    private_context: str = ""  # this learner's answer and grade (after the cache boundary)


def _binding(attempt_id: str | None, concept_id: str | None) -> dict:
    return {"attempt_id": attempt_id, "concept_id": concept_id}


def _record_tutor(store: StudyStore, course_id: str, data, attempt_id: str) -> None:
    record = data.record(attempt_id)
    event = store.event(
        HelpOpened,
        course_id,
        data.item_of(record),
        level="tutor",
        before_commit=True,
        attempt_id=attempt_id,
    )
    store.append(course_id, event)
    if not any(h.level == "tutor" for h in read_meta(data.paths, attempt_id).help):
        served = ServedHelp(
            level="tutor", content_markdown="", before_commit=True, at=now().isoformat()
        )
        update_meta(data.paths, attempt_id, lambda m: m.help.append(served))


def _attempt_context(data, attempt_id: str) -> tuple[str, str]:
    """(shared problem context, this learner's answer and grade)."""
    view = attempt_view(data, attempt_id)
    record = data.record(attempt_id)
    item = data.item_of(record)
    lines = [f"The problem (form: {item.form}):", view.item.stem]
    lines += [f"({s.label}) {s.stem}" for s in view.item.subparts]
    if view.reveal is None:
        note = "The learner has not answered yet: guide with questions, never give the solution."
        return "\n".join(lines), note
    if view.reveal.reference_markdown or view.reveal.worked_solution_markdown:
        lines += [
            "",
            "Reference:",
            view.reveal.worked_solution_markdown or view.reveal.reference_markdown,
        ]
    lines += ["", "Criteria:", *(f"- {c.text}" for c in view.reveal.criteria)]
    mine = ["The learner's answer:", describe_answer(item, attempt_id, view.answer)]
    return "\n".join(lines), "\n".join([*mine, *attempt_evidence(view)])


def _history(
    store: StudyStore, course_id: str, history_id: str | None, binding: dict
) -> tuple[str, list[tuple[str, str]]]:
    if history_id is None:
        return new_id("h"), []
    saved = read_json(store.paths(course_id).tutor_history(history_id))
    if not isinstance(saved, dict) or saved.get("binding") != binding:
        raise HTTPException(409, "This conversation belongs to another problem or topic.")
    return history_id, [(t["role"], t["text"]) for t in saved.get("turns", [])][-MAX_TURNS:]


def _unfinished(data, concepts: set[str] | None, exclude: str | None) -> list:
    """Unanswered attempts (sets included) and answered ones awaiting their reveal, on the
    given concepts (None: the whole course)."""
    found = []
    for record in data.state.attempts:
        if record.attempt_id == exclude or record.revealed:
            continue
        if concepts is not None and not concepts & set(record.concept_ids):
            continue
        if record.committed_at is None or not record.revealed:
            found.append(record)
    return found


def _require_revealed(record) -> None:
    require_confidence(record)
    raise Conflict(
        "See the solution of your answered problem first.",
        code="reveal_required",
        attempt_id=record.attempt_id,
    )


def open_scope(
    store: StudyStore,
    course_id: str,
    *,
    attempt_id: str | None,
    concept_id: str | None,
    history_id: str | None,
    assisted: bool,
) -> TutorScope:
    """Every check runs before anything is recorded: a refused request records no help."""
    with store.lock(course_id):
        require_no_exam_conditions(store, course_id, "The tutor")
        data = load(store, course_id)
        history_id, history = _history(
            store, course_id, history_id, _binding(attempt_id, concept_id)
        )
        concepts: set[str] | None = None
        record_help: list[str] = []
        if attempt_id is not None:
            require_released(store, course_id, attempt_id)
            record = data.record(attempt_id)
            if record.committed_at is None:
                if not assisted:
                    raise Conflict(
                        "Asking the tutor before you answer counts as help.",
                        attempt_id=attempt_id,
                    )
                record_help.append(attempt_id)
            elif not record.revealed:
                _require_revealed(record)
            concepts = set(record.concept_ids)
        concept = None
        if concept_id is not None:
            concept = data.snapshot.concept(concept_id)
            if concept is None:
                raise HTTPException(404, "Concept not found.")
            concepts = (concepts or set()) | {concept_id}
        others = _unfinished(data, concepts, attempt_id)
        for other in others:
            if other.committed_at is not None:
                _require_revealed(other)
        if others and not assisted:
            raise Conflict(
                "You have an unanswered problem on this topic; asking now counts as help.",
                attempt_id=others[0].attempt_id,
            )
        for help_id in [*record_help, *(o.attempt_id for o in others)]:
            _record_tutor(store, course_id, data, help_id)
        parts, private = [], ""
        if attempt_id is not None:
            shared, private = _attempt_context(data, attempt_id)
            parts.append(shared)
        if concept is not None:
            parts.append(f"Topic: {concept.title}\n{concept.summary}")
        course = store.course(course_id)
        header = f"Course: {course.title} (language: {course.language})"
        topic = concept or (
            data.snapshot.concept(data.record(attempt_id).concept_ids[0])
            if attempt_id is not None and data.record(attempt_id).concept_ids
            else None
        )
        if topic is not None:  # learner-specific: after the cache boundary
            about = learner_brief(store, course_id, topic)
        else:
            notes = learner_notes(store, course_id)
            about = "About the learner (in their own words):\n" + notes if notes else ""
        private = "\n\n".join(p for p in (private, about) if p)
        return TutorScope(history_id, history, "\n\n".join([header, *parts]), private)


def append_turns(
    store: StudyStore,
    course_id: str,
    history_id: str,
    attempt_id: str | None,
    concept_id: str | None,
    turns: list[dict],
) -> None:
    """Append `{role, text, modality?}` turns; voice and text share one history file."""
    path = store.paths(course_id).tutor_history(history_id)
    with store.lock(course_id):
        saved = read_json(path) or {"binding": _binding(attempt_id, concept_id), "turns": []}
        saved["turns"] = [*saved["turns"], *turns]
        write_json(path, saved)


def save_turn(
    store: StudyStore,
    course_id: str,
    history_id: str,
    attempt_id: str | None,
    concept_id: str | None,
    message: str,
    reply: str,
) -> None:
    turns = [{"role": "user", "text": message}, {"role": "assistant", "text": reply}]
    append_turns(store, course_id, history_id, attempt_id, concept_id, turns)
