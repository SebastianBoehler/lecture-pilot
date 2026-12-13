"""One correction of the first faulty step after feedback (study core §6).

A wrong MCQ choice is corrected by choosing the right option plus a one-line why (checked
deterministically; repeatable until right). Other items get one correction, checked by one
structured call that looks only at the first faulty step.
"""

from __future__ import annotations

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict

from lecturepilot.llm.provider_json_schema import provider_json_schema
from lecturepilot.study.events import CorrectionSubmitted
from lecturepilot.study_api.answers import load_answer
from lecturepilot.study_api.attempt_meta import CorrectionRecord, read_meta, update_meta
from lecturepilot.study_api.attempt_models import CorrectionResult
from lecturepilot.study_api.attempt_views import attempt_view, load
from lecturepilot.study_api.grader import grade_context
from lecturepilot.study_api.model_seam import StudyCall, StudyModels
from lecturepilot.study_api.store import StudyStore, now


class CorrectionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    success: bool
    feedback_markdown: str


INSTRUCTIONS = """A learner revises the FIRST faulty step of an answer after feedback.
Decide only whether this revision fixes that step (success) and give two or three sentences
of feedback in Markdown: what is now right, or the one thing still wrong. Do not grade the
rest of the answer and do not give the full solution."""


def _prepare(store: StudyStore, course_id: str, attempt_id: str):
    data = load(store, course_id)
    view = attempt_view(data, attempt_id)
    record = data.record(attempt_id)
    item = data.item_of(record)
    wrong_choice = (
        item.form == "mcq"
        and view.answer is not None
        and view.answer.choice is not None
        and view.answer.choice != item.private.mcq_key
    )
    if view.reveal is None:
        raise HTTPException(409, "Corrections come after the reference is shown.")
    if wrong_choice:
        if view.correction is not None and view.correction.success:
            raise HTTPException(409, "This choice was already corrected.")
    elif not view.correction_allowed:
        raise HTTPException(409, "No correction is expected for this attempt.")
    record = data.record(attempt_id)
    answer = load_answer(
        data.paths, record, paper=read_meta(data.paths, attempt_id).paper_set is not None
    )
    return item, view, wrong_choice, answer.markdown


async def correct(
    store: StudyStore,
    models: StudyModels,
    course_id: str,
    attempt_id: str,
    markdown: str,
    choice: str | None,
) -> CorrectionResult:
    item, view, wrong_choice, answer = await run_in_threadpool(
        _prepare, store, course_id, attempt_id
    )
    if not markdown.strip():
        raise HTTPException(422, "Write the corrected step (or one line on why).")
    if wrong_choice:
        if choice is None:
            raise HTTPException(422, "Choose the right option and say why in one line.")
        success = choice == item.private.mcq_key
        explanations = item.private.option_explanations or {}
        feedback = (
            explanations.get(item.private.mcq_key or "")
            or f"The right option is {item.private.mcq_key}."
            if success
            else "Not yet: compare that option with the explanation of the right one."
        )
    else:
        grade = view.grade
        call = StudyCall(
            stage="study.correction",
            instructions=INSTRUCTIONS,
            context=grade_context(item),
            prompt=(
                f"Original answer:\n{answer or '(handwritten)'}\n\n"
                f"Named error: {grade.named_error if grade else 'none'}\n"
                f"Hint given: {grade.correction_hint if grade else 'none'}\n\n"
                f"Revised step:\n{markdown}"
            ),
            schema=provider_json_schema(CorrectionOut),
            max_tokens=1_500,
        )
        output = (await models.structured.complete(call)).output
        parsed = CorrectionOut.model_validate(output)
        success, feedback = parsed.success, parsed.feedback_markdown
    return await run_in_threadpool(
        _record, store, course_id, attempt_id, markdown, choice, success, feedback
    )


def _record(store, course_id, attempt_id, markdown, choice, success, feedback):
    with store.lock(course_id):
        data = load(store, course_id)
        item = data.item_of(data.record(attempt_id))
        store.append(
            course_id,
            store.event(
                CorrectionSubmitted, course_id, item, attempt_id=attempt_id, success=success
            ),
        )
        record = CorrectionRecord(
            markdown=markdown,
            choice=choice,
            success=success,
            feedback_markdown=feedback,
            at=now().isoformat(),
        )
        update_meta(data.paths, attempt_id, lambda m: setattr(m, "correction", record))
    return CorrectionResult(success=success, feedback_markdown=feedback)
