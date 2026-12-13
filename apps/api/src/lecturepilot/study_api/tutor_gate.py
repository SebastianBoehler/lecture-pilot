"""Who may ask the tutor what, and what the tutor may see (sync; worker threads).

- During exam conditions in the course: refused (409 `mock_id`).
- An attempt that belongs to an open mock or worksheet: refused (409 with the set id).
- An `issued` attempt: only with `assisted: true`, recorded as `help_opened(tutor)` first
  (and once in the attempt's `help` list, without content: the chat is the content).
- A `committed` or `rated` attempt: refused until the reveal (confidence comes first).
- A concept request while an issued attempt on that concept is open: needs `assisted: true`
  and is recorded on each such attempt; else 409 with the first `attempt_id`.
- History files are bound to the attempt or concept they were created for.

The context holds the public stem before commit; the reference, criteria, the learner's
answer and grade only after the reveal. Sealed material never enters it.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException

from lecturepilot.study.events import HelpOpened
from lecturepilot.study_api.attempt_meta import ServedHelp, read_meta, update_meta
from lecturepilot.study_api.attempt_views import attempt_view, load
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.mock_store import require_no_exam_conditions
from lecturepilot.study_api.set_guard import require_released
from lecturepilot.study_api.store import StudyStore, new_id, now, read_json, write_json

MAX_TURNS = 20


@dataclass
class TutorScope:
    history_id: str
    history: list[tuple[str, str]]
    context: str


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


def _attempt_context(data, attempt_id: str) -> str:
    view = attempt_view(data, attempt_id)
    record = data.record(attempt_id)
    item = data.item_of(record)
    lines = [f"The learner works on this problem (form: {item.form}):", view.item.stem]
    lines += [f"({s.label}) {s.stem}" for s in view.item.subparts]
    if view.reveal is None:
        lines.append("They have not answered yet: guide with questions, never give the solution.")
        return "\n".join(lines)
    lines += ["", "Their answer:", (view.answer.markdown if view.answer else "") or "(on paper)"]
    if view.reveal.reference_markdown or view.reveal.worked_solution_markdown:
        lines += [
            "",
            "Reference:",
            view.reveal.worked_solution_markdown or view.reveal.reference_markdown,
        ]
    lines += ["", "Criteria:", *(f"- {c.text}" for c in view.reveal.criteria)]
    if view.grade is not None and not view.grade.withheld and view.grade.named_error:
        lines.append(f"Named error: {view.grade.named_error}")
    return "\n".join(lines)


def open_scope(
    store: StudyStore,
    course_id: str,
    *,
    attempt_id: str | None,
    concept_id: str | None,
    history_id: str | None,
    assisted: bool,
) -> TutorScope:
    with store.lock(course_id):
        require_no_exam_conditions(store, course_id, "The tutor")
        data = load(store, course_id)
        parts = []
        if attempt_id is not None:
            require_released(store, course_id, attempt_id)
            record = data.record(attempt_id)
            if record.committed_at is None:
                if not assisted:
                    raise Conflict(
                        "Asking the tutor before you answer counts as help.",
                        attempt_id=attempt_id,
                    )
                _record_tutor(store, course_id, data, attempt_id)
            elif not record.revealed:
                raise HTTPException(409, "Rate your confidence and reveal the solution first.")
            parts.append(_attempt_context(data, attempt_id))
        if concept_id is not None:
            concept = data.snapshot.concept(concept_id)
            if concept is None:
                raise HTTPException(404, "Concept not found.")
            if attempt_id is None:
                waiting = [
                    a.attempt_id
                    for a in data.state.open_attempts()
                    if concept_id in a.concept_ids and a.committed_at is None
                    and a.mode not in ("mock", "sealed_mock", "worksheet")
                ]  # fmt: skip
                if waiting and not assisted:
                    raise Conflict(
                        "You have an unanswered problem on this topic; asking now counts as help.",
                        attempt_id=waiting[0],
                    )
                for waiting_id in waiting:
                    _record_tutor(store, course_id, data, waiting_id)
            parts.append(f"Topic: {concept.title}\n{concept.summary}")
        binding = _binding(attempt_id, concept_id)
        history: list[tuple[str, str]] = []
        if history_id is not None:
            saved = read_json(store.paths(course_id).tutor_history(history_id))
            if not isinstance(saved, dict) or saved.get("binding") != binding:
                raise HTTPException(409, "This conversation belongs to another problem or topic.")
            history = [(t["role"], t["text"]) for t in saved.get("turns", [])][-MAX_TURNS:]
        else:
            history_id = new_id("h")
        course = store.course(course_id)
        header = f"Course: {course.title} (language: {course.language})"
        return TutorScope(history_id, history, "\n\n".join([header, *parts]))


def save_turn(
    store: StudyStore,
    course_id: str,
    history_id: str,
    attempt_id: str | None,
    concept_id: str | None,
    message: str,
    reply: str,
) -> None:
    path = store.paths(course_id).tutor_history(history_id)
    saved = read_json(path) or {"binding": _binding(attempt_id, concept_id), "turns": []}
    saved["turns"] = [*saved["turns"], {"role": "user", "text": message}]
    saved["turns"].append({"role": "assistant", "text": reply})
    write_json(path, saved)
