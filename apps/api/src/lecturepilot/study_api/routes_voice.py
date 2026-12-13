"""Live voice tutor (`/courses/{course_id}/study/voice`), see docs/voice.md.

- `GET status`: whether voice can start here (key and model), without side effects.
- `POST calls {sdp, attempt_id | concept_id, history_id?, assisted?, assisted_attempts?}`:
  course-wide gate (409, see voice_gate), create the Realtime call with the server-held key,
  attach the sideband, return `{sdp, voice_id, history_id}`. The offer must carry exactly
  one audio m-line and no data channel (400): session control stays on the server. 503
  without a key, 502 (fixed text) when the provider refuses. Creation is serialized and a
  new call replaces the active one, so at most one call is ever live.
- `GET {voice_id}/events`: SSE (`ready, caption, state, canvas, activity, usage, clock,
  notice, ended`), resumable with `Last-Event-ID`.
- `POST {voice_id}/ptt {action: down|up|cancel|stop}` (down and up re-check the gate; 409
  `{reason}` once the call has ended), `POST {voice_id}/ack {command_id, status}` once per
  canvas command, `DELETE {voice_id}` hangs up (502 while the provider has not confirmed;
  repeat to retry).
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
from lecturepilot.study_api.errors import Conflict
from lecturepilot.study_api.store import StudyStore, new_id
from lecturepilot.study_api.tutor_tools import TutorToolbox
from lecturepilot.study_api.voice_call import PTT_ACTIONS, VoiceCall
from lecturepilot.study_api.voice_gate import open_voice_scope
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
    assisted_attempts: list[str] = Field(default_factory=list, max_length=200)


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


def _check_offer(sdp: str) -> None:
    """Exactly one audio section and no data channel: the browser cannot steer the session."""
    media = [line for line in sdp.splitlines() if line.startswith("m=")]
    if len(media) != 1 or not media[0].startswith("m=audio "):
        raise HTTPException(400, "The offer must have exactly one audio section.")


def _prepare(store: StudyStore, course_id: str, body: CallBody):
    scope = open_voice_scope(
        store,
        course_id,
        attempt_id=body.attempt_id,
        concept_id=body.concept_id,
        history_id=body.history_id,
        assisted=body.assisted,
        assisted_attempts=body.assisted_attempts,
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
    _check_offer(body.sdp)
    async with study.voice.creating:  # exactly one call is ever live
        return await _create(course_id, body, store, study, request, client)


async def _create(course_id, body: CallBody, store, study: StudyServices, request, client):
    # End the old call first: its turns are saved before the new call reads the history,
    # and the provider must confirm every hang-up before a new call may cost anything.
    if not await study.voice.end_all("replaced"):
        raise HTTPException(502, "The previous voice call could not be ended. Try again.")
    scope, outline, language = await run_in_threadpool(_prepare, store, course_id, body)
    holder: list[VoiceCall] = []
    toolbox = TutorToolbox(
        store,
        course_id,
        canvas=VoiceCanvas(lambda e: holder[0].publish_threadsafe(e)),
        lesson_concept=body.concept_id,
        navigation=not scope.unanswered,
    )
    config = session_config(client.model, scope, toolbox.specs(), outline, language)
    try:
        created = await client.create_call(body.sdp, config)
    except RealtimeError as error:
        raise HTTPException(502, str(error)) from error
    study.voice.created(client, created.call_id)  # tracked until a VoiceCall owns it
    try:
        sideband = await client.attach(created.call_id)
    except RealtimeError as error:
        # Still tracked if the hang-up fails: the next create retries it first (else 502).
        await study.voice.hang_up_untracked(created.call_id)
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
    study.voice.owned(created.call_id)
    call.start()
    return {
        "sdp": created.answer_sdp,
        "voice_id": call.voice_id,
        "history_id": scope.tutor.history_id,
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
    if call.ended is not None or not await call.ptt(body.action):
        raise Conflict("This voice call has ended.", reason=str(call.ended))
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
    if not call.hung_up:
        raise HTTPException(502, "Could not confirm the hang-up with the voice provider.")
    return {"ended": call.ended}
