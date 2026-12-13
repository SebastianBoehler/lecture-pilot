"""Tutor stream (`POST /courses/{course_id}/study/tutor/stream`), NDJSON events.

Events: `activity` (a real tool call), `delta` (append), then one `result {message,
citations, history_id}` or `error {message}`. Gating happens before the stream starts
(`tutor_gate.py`); citations are the open course pages the tutor actually read.
"""

from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.model_seam import TutorCall, TutorTools
from lecturepilot.study_api.page_access import open_materials, read_visible, search_pages
from lecturepilot.study_api.store import StudyStore
from lecturepilot.study_api.tutor_gate import open_scope, save_turn

router = APIRouter(prefix="/courses/{course_id}/study/tutor")
Store = Annotated[StudyStore, Depends(study_store)]
Services = Annotated[StudyServices, Depends(services)]
PAGE_CHARS = 6_000

INSTRUCTIONS = """You are the learner's tutor for one university course.
- Ground explanations in the course pages: search_pages finds pages, read_page reads one.
  Cite only pages you read; never link outside the app.
- Before the learner has answered a problem, never give its solution or final result:
  ask one guiding question or point to the relevant idea instead.
- After the reveal, explain the reference and the learner's first faulty step.
- Be brief (at most about 200 words) unless asked for more. Use Markdown and $...$ math.
- Answer in the learner's language."""


class TutorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4_000)
    attempt_id: str | None = None
    concept_id: str | None = None
    history_id: str | None = None
    assisted: bool = False


def _line(event: dict) -> bytes:
    return (json.dumps(event, ensure_ascii=False) + "\n").encode()


def _tools(store: StudyStore, course_id: str, citations: list[dict]) -> TutorTools:
    paths = {m.digest: m.path for m in open_materials(store, course_id)}

    def read_page(material_digest: str, page: int) -> str:
        try:
            text = read_visible(store, course_id, material_digest, int(page))
        except HTTPException:
            return "This page is not available."
        key = (material_digest, int(page))
        if all((c["material_digest"], c["page"]) != key for c in citations):
            excerpt = " ".join(text.split())[:200]
            citations.append(
                {
                    "material_digest": material_digest,
                    "page": int(page),
                    "path": paths.get(material_digest),
                    "excerpt": excerpt,
                }
            )
        return text[:PAGE_CHARS]

    def search(query: str) -> list[dict]:
        try:
            return [h.model_dump() for h in search_pages(store, course_id, query).hits]
        except HTTPException:
            return []

    return TutorTools(read_page=read_page, search=search)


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
    citations: list[dict] = []
    tools = await run_in_threadpool(_tools, store, course_id, citations)
    call = TutorCall(
        INSTRUCTIONS, scope.context, scope.history, body.message, tools, scope.private_context
    )

    async def events():
        reply = ""
        try:
            async for event in study.models.tutor.stream(call):
                kind = event.get("type")
                if kind == "delta" and event.get("text"):
                    yield _line({"type": "delta", "text": event["text"]})
                elif kind == "activity":
                    yield _line({"type": "activity", "tool": event.get("tool")})
                elif kind == "final":
                    reply = event.get("text") or ""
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
            result = {"message": reply, "citations": citations, "history_id": scope.history_id}
            yield _line({"type": "result", "result": result})
        except Exception as error:  # reported in-band: the HTTP status is already sent
            yield _line({"type": "error", "message": str(error)[:300] or type(error).__name__})

    return StreamingResponse(events(), media_type="application/x-ndjson")
