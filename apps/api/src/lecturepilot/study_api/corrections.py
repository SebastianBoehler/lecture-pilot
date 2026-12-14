"""One correction of the first faulty step after feedback (study core §6).

A wrong MCQ choice is corrected by choosing the right option plus a one-line why (checked
deterministically; repeatable until right). Other items get one correction, checked by one
structured call (if that call fails, the correction is recorded as unchecked so the day goes on) that looks only at the first faulty step. After the cache boundary that call
sees the learner's whole original answer (structured fields and photos), the missed criteria
(unmet, unclear or not shown) and the feedback given; paper work that was never uploaded limits it to checking the revised
step against the rubric.
"""

from __future__ import annotations

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, ValidationError

from lecturepilot.llm.model_client import ModelExecutionError
from lecturepilot.llm.provider_json_schema import provider_json_schema
from lecturepilot.llm.providers import ProviderConfigurationError
from lecturepilot.study.events import CorrectionSubmitted
from lecturepilot.study_api.answer_text import UNSEEN, describe_answer
from lecturepilot.study_api.answers import image_bytes, load_answer
from lecturepilot.study_api.attempt_meta import CorrectionRecord, read_meta, update_meta
from lecturepilot.study_api.attempt_models import CorrectionResult
from lecturepilot.study_api.attempt_views import attempt_view, load
from lecturepilot.study_api.grader import grade_context
from lecturepilot.study_api.model_seam import StudyCall, StudyModels, public_error
from lecturepilot.study_api.store import StudyStore, now


class CorrectionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    success: bool
    feedback_markdown: str


INSTRUCTIONS = """A learner revises the FIRST faulty step of an answer after feedback.
Decide only whether this revision fixes that step (success) and give two or three sentences
of feedback in Markdown: what is now right, or the one thing still wrong. Do not grade the
rest of the answer and do not give the full solution. If the original work is not available,
judge only whether the revised step is correct against the rubric and reference.
A criterion marked unclear may have been right but ambiguous: then making it explicit is a
fix. One marked not shown was missing: then adding it is a fix.
The revision is typed text only. When the faulty step is a sketch or diagram, judge the
construction the learner describes in words (what is drawn, labelled, shaded or where) and
never describe a drawing you did not see."""

SHOWN = {
    "unclear": " (unclear in the answer, not necessarily wrong)",
    "not_elicited": " (not shown in the answer)",
}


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
    meta = read_meta(data.paths, attempt_id)
    stored = load_answer(data.paths, record, paper=meta.paper_set is not None)
    directory = data.paths.answer_dir(attempt_id)
    images = [image_bytes(directory, n, data.paths.root) for n in [*stored.images, *meta.photos]]
    return item, view, wrong_choice, _original(item, attempt_id, view), images


def _original(item, attempt_id: str, view) -> str:
    """The learner's answer, missed criteria and the feedback given (private to them)."""
    lines = ["Original answer:", describe_answer(item, attempt_id, view.answer)]
    grade = view.grade
    if grade is not None and grade.verdicts:
        outcome = {v.criterion_id: v.outcome for v in grade.verdicts if not v.met}
    else:
        unmet = item.private.criterion_ids() - set(view.criteria_met or [])
        outcome = dict.fromkeys(unmet, "unmet")
    texts = [
        f"- {c.text}{SHOWN.get(outcome[c.id], '')}"
        for c in item.private.criteria
        if c.id in outcome
    ]
    lines += ["", "Missed criteria:", *(texts or ["(none recorded)"])]
    if grade is not None and not grade.withheld:
        lines.append(f"Named error: {grade.named_error or 'none'}")
        lines.append(f"Hint given: {grade.correction_hint or 'none'}")
    return "\n".join(lines)


async def correct(
    store: StudyStore,
    models: StudyModels,
    course_id: str,
    attempt_id: str,
    markdown: str,
    choice: str | None,
) -> CorrectionResult:
    item, view, wrong_choice, original, images = await run_in_threadpool(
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
        unseen = UNSEEN in original and not images
        task = (
            "The original work is not available: judge only the revised step."
            if unseen
            else "Judge whether the revision fixes the first faulty step of this work."
        )
        call = StudyCall(
            stage="study.correction",
            instructions=INSTRUCTIONS,
            context=grade_context(item),
            prompt=f"{original}\n\n{task}\n\nRevised step:\n{markdown}",
            schema=provider_json_schema(CorrectionOut),
            images=tuple(images),
            max_tokens=1_500,
        )
        try:
            output = (await models.structured.complete(call)).output
            parsed = CorrectionOut.model_validate(output)
            success, feedback = parsed.success, parsed.feedback_markdown
        except (ModelExecutionError, ProviderConfigurationError, ValidationError) as exc:
            # Unchecked, not failed: the correction is recorded so the plan moves on.
            success, feedback = None, f"This correction could not be checked. {public_error(exc)}"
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
