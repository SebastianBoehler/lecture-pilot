"""Tutor stream (`POST /courses/{course_id}/study/tutor/stream`), NDJSON events.

Events: `activity` (a real tool call), `delta` (append), `canvas {command}` (a validated
canvas command, as on the voice stream; text chat does not wait for an acknowledgement),
then one `result {message, citations, history_id}` or `error {message}`. Gating happens
before the stream starts (`tutor_gate.py`); citations are the open course pages the tutor
actually read. The tools are the shared registry in `tutor_tools.py`.
"""

from __future__ import annotations

from lecturepilot.study_api.teaching import IMPASSE

import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from lecturepilot.study_api.canvas_channel import TextCanvas
from lecturepilot.study_api.canvas_lesson import read_lesson
from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.model_seam import TutorCall, public_error
from lecturepilot.study_api.store import StudyStore
from lecturepilot.study_api.tutor_gate import open_scope, save_turn
from lecturepilot.study_api.tutor_tools import TutorToolbox

log = logging.getLogger(__name__)

router = APIRouter(prefix="/courses/{course_id}/study/tutor")
Store = Annotated[StudyStore, Depends(study_store)]
Services = Annotated[StudyServices, Depends(services)]

INSTRUCTIONS = (
    IMPASSE
    + """You are the learner's tutor for one course.
- Ground explanations in the course pages: search_pages finds pages, read_page reads one.
  Cite only pages you read; never link outside the app.
- You can show things on the learner's screen: focus or highlight a passage of the lesson
  on screen, open_page for a course page, show_plot for a function graph, open_lesson for
  another topic's lesson. Use them when a view helps; mention what you showed.
- Before the learner has answered a problem, never give its solution or final result:
  ask one guiding question or point to the relevant idea instead.
- After the reveal, explain the reference and the learner's first faulty step.
- Teach from what you know about the learner (their level, prerequisites, mistakes, how this
  attempt went); never name these labels or lists to them. If they could not start or a
  prerequisite needs work, first refresh that prerequisite briefly, then walk the first step.
  After a confident wrong answer, first ask how they reasoned to find the misconception, then
  correct it. After a solid answer, pose one variation instead of re-explaining.
- Be brief (at most about 200 words) unless asked for more. Use Markdown and $...$ math.
- Answer in the learner's language.
- Adapt to what you know about the learner. When they tell you about a gap in prior knowledge,
  their background or how they want explanations, save it with remember_learner in one
  sentence, then teach the missing basics step by step. Say that later lessons will use it and
  that "Explain differently" under a lesson rewrites it for them."""
)


class TutorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4_000)
    attempt_id: str | None = None
    concept_id: str | None = None
    history_id: str | None = None
    assisted: bool = False


def _line(event: dict) -> bytes:
    return (json.dumps(event, ensure_ascii=False) + "\n").encode()


def _outline(store: StudyStore, course_id: str, concept_id: str | None) -> str:
    lesson = read_lesson(store, course_id, concept_id) if concept_id else None
    return lesson.outline() if lesson else ""


@router.post("/stream")
async def stream(course_id: str, body: TutorBody, store: Store, study: Services):
    scope = await run_in_threadpool(
        lambda: open_scope(
            store,
            course_id,
            attempt_id=body.attempt_id,
            concept_id=body.concept_id,
            history_id=body.history_id,
            assisted=body.assisted,
        )
    )
    canvas = TextCanvas()
    tools = TutorToolbox(
        store,
        course_id,
        canvas=canvas,
        lesson_concept=body.concept_id,
        navigation=body.attempt_id is None,  # an attempt's chat stays on the problem
    )
    outline = await run_in_threadpool(_outline, store, course_id, body.concept_id)
    context = "\n\n".join(part for part in (scope.context, outline) if part)
    call = TutorCall(
        INSTRUCTIONS, context, scope.history, body.message, tools, scope.private_context
    )

    async def events():
        reply = ""
        try:
            async for event in study.models.tutor.stream(call):
                for command in canvas.drain():
                    yield _line({"type": "canvas", "command": command})
                kind = event.get("type")
                if kind == "delta" and event.get("text"):
                    yield _line({"type": "delta", "text": event["text"]})
                elif kind == "activity":
                    yield _line({"type": "activity", "tool": event.get("tool")})
                elif kind == "final":
                    reply = event.get("text") or ""
            for command in canvas.drain():
                yield _line({"type": "canvas", "command": command})
            await run_in_threadpool(
                save_turn,
                store,
                course_id,
                scope.history_id,
                body.attempt_id,
                body.concept_id,
                body.message,
                reply,
            )
            result = {
                "message": reply,
                "citations": tools.citations,
                "history_id": scope.history_id,
            }
            yield _line({"type": "result", "result": result})
        except Exception as error:  # reported in-band: the HTTP status is already sent
            log.warning("tutor stream failed: %s", type(error).__name__)
            yield _line({"type": "error", "message": public_error(error)})

    return StreamingResponse(events(), media_type="application/x-ndjson")
