"""Live voice tutor (`/courses/{course_id}/study/voice`), see docs/voice.md.

- `GET status`: whether voice can start here (key and model), without side effects.
- `POST calls {sdp, attempt_id | concept_id, history_id?, assisted?}`: gate (409 like the
  text tutor; listen-only for an unaided, unanswered attempt), create the Realtime call with
  the server-held key, attach the sideband, return `{sdp, voice_id, history_id, mode}`.
  503 without a key, 502 when the provider refuses. A new call replaces the active one.
- `GET {voice_id}/events`: SSE (`ready, caption, state, canvas, activity, usage, clock,
  notice, ended`), resumable with `Last-Event-ID`.
- `POST {voice_id}/ptt {action: down|up|cancel|stop}`, `POST {voice_id}/ack {command_id,
  status}` once a canvas command is painted and visible, `DELETE {voice_id}` hangs up.
"""

from __future__ import annotations

import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from lecturepilot.llm.realtime import MAX_SDP, RealtimeError, VoiceUnavailable
from lecturepilot.study_api.canvas_channel import ACK_STATUSES, VoiceCanvas
from lecturepilot.study_api.canvas_lesson import read_lesson
from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.store import StudyStore, new_id
from lecturepilot.study_api.tutor_tools import TutorToolbox
from lecturepilot.study_api.voice_call import PTT_ACTIONS, VoiceCall
from lecturepilot.study_api.voice_gate import LISTEN, open_voice_scope
from lecturepilot.study_api.voice_prompt import session_config

router = APIRouter(prefix="/courses/{course_id}/study/voice")
Store = Annotated[StudyStore, Depends(study_store)]
Services = Annotated[StudyServices, Depends(services)]


class CallBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sdp: str = Field(min_length=10, max_length=MAX_SDP, pattern=r"^v=0")
    attempt_id: str | None = None
    concept_id: str | None = None
    history_id: str | None = None
    assisted: bool = False


class PttBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal[PTT_ACTIONS]  # type: ignore[valid-type]


class AckBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    command_id: str = Field(min_length=1, max_length=80)
    status: Literal[ACK_STATUSES]  # type: ignore[valid-type]
    detail: str | None = Field(default=None, max_length=200)


@router.get("/status")
def status(study: Services) -> dict:
    try:
        client = study.realtime()
    except VoiceUnavailable as error:
        return {"available": False, "reason": str(error)}
    return {"available": True, "model": client.model}


def _call(study: StudyServices, course_id: str, voice_id: str) -> VoiceCall:
    call = study.voice.get(course_id, voice_id)
    if call is None:
        raise HTTPException(404, "Voice call not found.")
    return call


def _prepare(store: StudyStore, course_id: str, body: CallBody):
    scope = open_voice_scope(
        store,
        course_id,
        attempt_id=body.attempt_id,
        concept_id=body.concept_id,
        history_id=body.history_id,
        assisted=body.assisted,
    )
    lesson = read_lesson(store, course_id, body.concept_id) if body.concept_id else None
    language = store.course(course_id).language
    return scope, (lesson.outline() if lesson else None), language


@router.post("/calls", status_code=201)
async def create(course_id: str, body: CallBody, store: Store, study: Services, request: Request):
    try:
        client = study.realtime()
    except VoiceUnavailable as error:
        raise HTTPException(503, str(error)) from error
    scope, outline, language = await run_in_threadpool(_prepare, store, course_id, body)
    holder: list[VoiceCall] = []
    toolbox = TutorToolbox(
        store,
        course_id,
        canvas=None
        if scope.mode == LISTEN
        else VoiceCanvas(lambda e: holder[0].publish_threadsafe(e)),
        lesson_concept=body.concept_id,
        navigation=not scope.unanswered,
        pages=scope.mode != LISTEN,
    )
    config = session_config(client.model, scope, toolbox.specs(), outline, language)
    try:
        created = await client.create_call(body.sdp, config)
    except RealtimeError as error:
        raise HTTPException(502, str(error)) from error
    try:
        sideband = await client.attach(created.call_id)
    except RealtimeError as error:
        await client.hangup(created.call_id)
        raise HTTPException(502, str(error)) from error
    call = VoiceCall(
        voice_id=new_id("v"),
        course_id=course_id,
        store=store,
        client=client,
        call_id=created.call_id,
        sideband=sideband,
        scope=scope,
        toolbox=toolbox,
        recorder=getattr(request.app.state, "model_usage", None),
        model=client.model,
    )
    holder.append(call)
    await study.voice.replace(call)
    call.start()
    return {
        "sdp": created.answer_sdp,
        "voice_id": call.voice_id,
        "history_id": scope.tutor.history_id,
        "mode": scope.mode,
        "model": client.model,
    }


@router.get("/{voice_id}/events")
async def events(
    course_id: str,
    voice_id: str,
    study: Services,
    after: int = 0,
    last_event_id: Annotated[str | None, Header()] = None,
):
    call = _call(study, course_id, voice_id)
    if last_event_id and last_event_id.isdigit():
        after = max(after, int(last_event_id))

    async def lines():
        yield b"retry: 2000\n\n"
        async for event in call.stream(after):
            if event is None:
                yield b": keep-alive\n\n"
                continue
            data = json.dumps(event, ensure_ascii=False)
            yield f"id: {event['n']}\ndata: {data}\n\n".encode()

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(lines(), media_type="text/event-stream", headers=headers)


@router.post("/{voice_id}/ptt")
async def ptt(course_id: str, voice_id: str, body: PttBody, study: Services) -> dict:
    call = _call(study, course_id, voice_id)
    if call.ended is not None:
        raise HTTPException(409, "This voice call has ended.")
    await call.ptt(body.action)
    return {"ok": True}


@router.post("/{voice_id}/ack")
def ack(course_id: str, voice_id: str, body: AckBody, study: Services) -> dict:
    call = _call(study, course_id, voice_id)
    canvas = call.toolbox.canvas
    accepted = canvas is not None and canvas.ack(body.command_id, body.status, body.detail)
    return {"accepted": accepted}


@router.delete("/{voice_id}")
async def hang_up(course_id: str, voice_id: str, study: Services) -> dict:
    call = _call(study, course_id, voice_id)
    await call.end("hangup")
    return {"ended": call.ended}
