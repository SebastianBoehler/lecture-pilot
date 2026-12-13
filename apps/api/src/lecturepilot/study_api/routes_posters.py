"""Topic poster routes: generated on first read (202 while generating), then served.

`study-cache/posters/<concept>.json` holds `{status: generating|ready|failed, key, ...}`.
`key` hashes the prompt version, the concept's title and summary and the course language;
a poster whose key no longer matches regenerates. A failure answers 502 until the key
changes or `regenerate` is called. Refused under exam conditions (409 `mock_id`).
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.item_wire import Wire
from lecturepilot.study_api.lessons import concept_excerpts
from lecturepilot.study_api.mock_store import require_no_exam_conditions
from lecturepilot.study_api.model_seam import StudyModels
from lecturepilot.study_api.poster_content import POSTER_PROMPT, poster_call
from lecturepilot.study_api.store import StudyStore, now, read_json, write_json

log = logging.getLogger(__name__)
router = APIRouter(prefix="/courses/{course_id}/posters/{concept_id}")
Store = Annotated[StudyStore, Depends(study_store)]
Services = Annotated[StudyServices, Depends(services)]
GENERATING = {"status": "generating"}


class PosterView(Wire):
    concept_id: str
    generated_at: datetime
    caption: str
    visual: dict[str, Any]


def poster_path(store: StudyStore, course_id: str, concept_id: str) -> Path:
    return store.paths(course_id).poster(concept_id)


def _concept(store: StudyStore, course_id: str, concept_id: str):
    concept = store.require_snapshot(course_id).concept(concept_id)
    if concept is None:
        raise HTTPException(404, "Concept not found.")
    return concept


def _key(store: StudyStore, course_id: str, concept_id: str) -> str:
    concept = _concept(store, course_id, concept_id)
    language = store.course(course_id).language
    text = "\n".join([POSTER_PROMPT, language, concept.title, concept.summary])
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _read(store: StudyStore, course_id: str, concept_id: str, running: bool, restart=False):
    require_no_exam_conditions(store, course_id, "Posters")
    key = _key(store, course_id, concept_id)
    path = poster_path(store, course_id, concept_id)
    record = read_json(path) or {}
    if not restart and record.get("key") == key and record.get("status") == "ready":
        return PosterView(
            concept_id=concept_id,
            generated_at=datetime.fromisoformat(record["generated_at"]),
            caption=record["caption"],
            visual=record["visual"],
        )
    if running:
        return GENERATING
    if not restart and record.get("key") == key and record.get("status") == "failed":
        raise HTTPException(502, {"code": "poster_failed", "error": record.get("error")})
    write_json(path, {"status": "generating", "key": key})
    return None


async def _generate(models: StudyModels, store: StudyStore, course_id: str, concept_id: str):
    def inputs():
        snapshot = store.require_snapshot(course_id)
        concept = _concept(store, course_id, concept_id)
        guarded = [i for i in snapshot.items if concept_id in i.concept_ids]
        language = store.course(course_id).language
        excerpts = concept_excerpts(store, course_id, concept)
        call = poster_call(
            concept.title, concept.summary, concept.kind, language, excerpts, guarded
        )
        return call, _key(store, course_id, concept_id)

    call, key = await run_in_threadpool(inputs)
    path = await run_in_threadpool(poster_path, store, course_id, concept_id)
    try:
        reply = await models.structured.complete(call)
    except Exception as error:  # surfaced to the reader as a failed generation
        log.warning("poster %s/%s failed: %s", course_id, concept_id, error)
        failed = {"status": "failed", "key": key, "error": str(error)[:300] or "Failed."}
        await run_in_threadpool(write_json, path, failed)
        return
    record = {
        "status": "ready",
        "key": key,
        "generated_at": now().isoformat(),
        "model": reply.model,
        **reply.output,
    }
    await run_in_threadpool(write_json, path, record)


def _start(study: StudyServices, store: StudyStore, course_id: str, concept_id: str) -> None:
    work = lambda: _generate(study.models, store, course_id, concept_id)  # noqa: E731
    study.posters.start(course_id, concept_id, work)


@router.get("", response_model=None)
async def poster(course_id: str, concept_id: str, store: Store, study: Services):
    running = study.posters.running(course_id, concept_id)
    found = await run_in_threadpool(_read, store, course_id, concept_id, running)
    if isinstance(found, PosterView):
        return found
    if found is None:
        _start(study, store, course_id, concept_id)
    return JSONResponse(GENERATING, status_code=202)


@router.post("/regenerate", status_code=202)
async def regenerate(course_id: str, concept_id: str, store: Store, study: Services) -> dict:
    if not study.posters.running(course_id, concept_id):
        await run_in_threadpool(_read, store, course_id, concept_id, False, True)
        _start(study, store, course_id, concept_id)
    return GENERATING
