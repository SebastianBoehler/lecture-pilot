"""Topic poster routes: generated on first read (202 while generating), then served.

`study-cache/posters/<concept>.json` holds `{status: generating|ready|failed, generation,
key, sources, ...}`. `key` hashes the prompt version, the knowledge revision, the concept's
title and summary and the course language. A poster is served only while its key matches
and every page it was made from is still an open teaching page; otherwise it regenerates.
A failure answers 502 until the key changes or `regenerate` is called. Only the generation
that claimed the record may publish, and only if its inputs are still current. Refused
under exam conditions (409 `mock_id`), including `regenerate`.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.item_wire import Wire
from lecturepilot.study_api.job_records import lock_for, new_generation, read_record, write_record
from lecturepilot.study_api.lessons import concept_excerpts
from lecturepilot.study_api.mock_store import require_no_exam_conditions
from lecturepilot.study_api.model_seam import StudyModels
from lecturepilot.study_api.page_access import open_materials
from lecturepilot.study_api.poster_content import POSTER_PROMPT, poster_call
from lecturepilot.study_api.store import StudyStore, now

log = logging.getLogger(__name__)
router = APIRouter(prefix="/courses/{course_id}/posters/{concept_id}")
Store = Annotated[StudyStore, Depends(study_store)]
Services = Annotated[StudyServices, Depends(services)]
GENERATING = {"status": "generating"}
TEACHING = {"slides", "script", "notes", "formula_sheet"}


class PosterView(Wire):
    concept_id: str
    generated_at: datetime
    caption: str
    visual: dict[str, Any]


def _inputs(store: StudyStore, course_id: str, concept_id: str):
    """Snapshot, concept, language and key from one snapshot read."""
    snapshot = store.require_snapshot(course_id)
    concept = snapshot.concept(concept_id)
    if concept is None:
        raise HTTPException(404, "Concept not found.")
    language = store.course(course_id).language
    text = "\n".join([POSTER_PROMPT, snapshot.revision, language, concept.title, concept.summary])
    return snapshot, concept, language, hashlib.sha256(text.encode()).hexdigest()[:16]


def _teaching(store: StudyStore, course_id: str) -> set[str]:
    return {m.digest for m in open_materials(store, course_id) if m.role in TEACHING}


def _current(store: StudyStore, course_id: str, record: dict, key: str) -> bool:
    if record.get("status") != "ready" or record.get("key") != key:
        return False
    return set(record.get("sources", [])) <= _teaching(store, course_id)


def _claim(store: StudyStore, course_id: str, concept_id: str, running: bool, restart=False):
    """The current poster, GENERATING, or the id of a newly claimed generation (atomic)."""
    require_no_exam_conditions(store, course_id, "Posters")
    _, _, _, key = _inputs(store, course_id, concept_id)
    paths = store.paths(course_id)
    path = paths.poster(concept_id)
    with lock_for(path):
        record = read_record(path, paths.course_root)
        if not restart and _current(store, course_id, record, key):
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
        generation = new_generation()
        claim = {"status": "generating", "generation": generation, "key": key}
        write_record(path, claim, paths.course_root)
        return generation


def _publish(store: StudyStore, course_id: str, concept_id: str, generation: str, record: dict):
    paths = store.paths(course_id)
    path = paths.poster(concept_id)
    with lock_for(path):
        previous = read_record(path, paths.course_root)
        if previous.get("generation") != generation:
            return  # superseded by a later claim
        if record["status"] == "ready":
            _, _, _, key = _inputs(store, course_id, concept_id)
            if not _current(store, course_id, record, key):
                return  # inputs changed while the model ran: the next read starts again
        # A failure before the key was known keeps the claimed key, so it is not retried
        # on every read.
        key = record.get("key") or previous.get("key")
        write_record(path, {**record, "key": key, "generation": generation}, paths.course_root)


async def _generate(
    models: StudyModels, store: StudyStore, course_id: str, concept_id: str, generation: str
) -> None:
    key = None
    try:

        def prepare():
            snapshot, concept, language, key = _inputs(store, course_id, concept_id)
            guarded = [  # only items a learner can practise; sealed papers stay isolated
                i for i in snapshot.items if concept_id in i.concept_ids and i.status == "active"
            ]
            excerpts = concept_excerpts(store, course_id, concept, roles=TEACHING)
            call = poster_call(
                concept.title, concept.summary, concept.kind, language, excerpts, guarded
            )
            return call, key, sorted({e.material_digest for e in excerpts})

        call, key, sources = await run_in_threadpool(prepare)
        reply = await models.structured.complete(call)
        record = {
            "status": "ready",
            "key": key,
            "sources": sources,
            "generated_at": now().isoformat(),
            "model": reply.model,
            **reply.output,
        }
    except Exception as error:  # surfaced to the reader as a failed generation
        log.warning("poster %s/%s failed: %s", course_id, concept_id, error)
        record = {"status": "failed", "key": key, "error": str(error)[:300] or "Failed."}
    await run_in_threadpool(_publish, store, course_id, concept_id, generation, record)


def _start(study: StudyServices, store: StudyStore, course_id: str, concept_id: str, gen: str):
    work = lambda: _generate(study.models, store, course_id, concept_id, gen)  # noqa: E731
    study.posters.start(course_id, concept_id, work)


@router.get("", response_model=None)
async def poster(course_id: str, concept_id: str, store: Store, study: Services):
    running = study.posters.running(course_id, concept_id)
    found = await run_in_threadpool(_claim, store, course_id, concept_id, running)
    if isinstance(found, PosterView):
        return found
    if isinstance(found, str):
        _start(study, store, course_id, concept_id, found)
    return JSONResponse(GENERATING, status_code=202)


@router.post("/regenerate", status_code=202)
async def regenerate(course_id: str, concept_id: str, store: Store, study: Services) -> dict:
    running = study.posters.running(course_id, concept_id)
    found = await run_in_threadpool(_claim, store, course_id, concept_id, running, True)
    if isinstance(found, str):
        _start(study, store, course_id, concept_id, found)
    return GENERATING
