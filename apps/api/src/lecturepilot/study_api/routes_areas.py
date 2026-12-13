"""Subject area routes: generated on first read (202 while the one call runs), then served.

Refused under exam conditions (409 `mock_id`). A failed generation answers 502 until the
course's concepts change or `regenerate` is called.
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from lecturepilot.study_api.area_content import build_areas
from lecturepilot.study_api.area_store import (
    AREAS_FORMAT,
    assignment,
    carry_owner_edits,
    concepts_key,
    is_current,
    read_areas,
    update,
)
from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.item_wire import Wire
from lecturepilot.study_api.mock_store import require_no_exam_conditions
from lecturepilot.study_api.model_seam import StudyModels
from lecturepilot.study_api.store import StudyStore, now

log = logging.getLogger(__name__)
router = APIRouter(prefix="/courses/{course_id}/knowledge/areas")
Store = Annotated[StudyStore, Depends(study_store)]
Services = Annotated[StudyServices, Depends(services)]
GENERATING = {"status": "generating"}
KEY = "areas"


class AreaView(Wire):
    id: str
    title: str
    exam_weight: float  # sum of the member topics' shares, 0..1
    concept_count: int
    order: int  # 0 = largest exam weight


class AreasView(Wire):
    areas: list[AreaView]


class AreaPatch(Wire):
    title: str


def areas_view(store: StudyStore, course_id: str, record: dict) -> AreasView:
    from lecturepilot.study_api.routes_knowledge import concept_weights

    weights = concept_weights(store, course_id)
    owner = assignment(record)
    rows = []
    for area in record.get("areas", []):
        members = [c for c, a in owner.items() if a == area["id"] and c in weights]
        if members:
            rows.append((area, sum(weights[c] for c in members), len(members)))
    rows.sort(key=lambda r: (-r[1], r[0]["title"].lower()))
    return AreasView(
        areas=[
            AreaView(
                id=a["id"], title=a["title"], exam_weight=round(w, 6), concept_count=n, order=i
            )
            for i, (a, w, n) in enumerate(rows)
        ]
    )


def _read(store: StudyStore, course_id: str, running: bool, restart: bool = False):
    require_no_exam_conditions(store, course_id, "Subject areas")
    snapshot = store.require_snapshot(course_id)
    language = store.course(course_id).language
    ids = {c.id for c in snapshot.concepts}
    record = read_areas(store, course_id)
    if not restart and is_current(record, ids, language):
        return areas_view(store, course_id, record)
    if running:
        return GENERATING
    key = concepts_key(ids, language)
    if not restart and record.get("status") == "failed" and record.get("concepts_key") == key:
        raise HTTPException(502, {"code": "areas_failed", "error": record.get("error")})
    update(store, course_id, lambda r: {**r, "status": "generating", "concepts_key": key})
    return None


async def _generate(models: StudyModels, store: StudyStore, course_id: str) -> None:
    def inputs():
        snapshot = store.require_snapshot(course_id)
        return list(snapshot.concepts), store.course(course_id).language

    concepts, language = await run_in_threadpool(inputs)
    key = concepts_key((c.id for c in concepts), language)
    try:
        fresh, model = await build_areas(models, concepts, language)
    except Exception as error:  # surfaced to the reader as a failed generation
        log.warning("areas %s failed: %s", course_id, error)
        message = str(error)[:300] or "Generation failed."
        failed = {"status": "failed", "error": message, "concepts_key": key}
        await run_in_threadpool(update, store, course_id, lambda r: {**r, **failed})
        return

    def save(previous: dict) -> dict:
        areas, moves = carry_owner_edits(fresh, previous)
        return {
            "status": "ready",
            "format": AREAS_FORMAT,
            "language": language,
            "concepts_key": key,
            "generated_at": now().isoformat(),
            "model": model,
            "areas": areas,
            "moves": moves,
        }

    await run_in_threadpool(update, store, course_id, save)


def _start(study: StudyServices, store: StudyStore, course_id: str) -> None:
    study.areas.start(course_id, KEY, lambda: _generate(study.models, store, course_id))


@router.get("", response_model=None)
async def areas(course_id: str, store: Store, study: Services):
    running = study.areas.running(course_id, KEY)
    found = await run_in_threadpool(_read, store, course_id, running)
    if isinstance(found, AreasView):
        return found
    if found is None:
        _start(study, store, course_id)
    return JSONResponse(GENERATING, status_code=202)


@router.post("/regenerate", status_code=202)
async def regenerate(course_id: str, store: Store, study: Services) -> dict:
    if not study.areas.running(course_id, KEY):
        await run_in_threadpool(_read, store, course_id, False, True)
        _start(study, store, course_id)
    return GENERATING


def _rename(store: StudyStore, course_id: str, area: str, title: str) -> AreasView:
    title = " ".join(title.split())
    if not title or len(title) > 60:
        raise HTTPException(422, "An area title needs 1 to 60 characters.")

    def change(record: dict) -> dict:
        if area not in {a["id"] for a in record.get("areas", [])}:
            raise HTTPException(404, "Area not found.")
        renamed = [
            {**a, "title": title, "title_source": "owner"} if a["id"] == area else a
            for a in record["areas"]
        ]
        return {**record, "areas": renamed}

    return areas_view(store, course_id, update(store, course_id, change))


@router.patch("/{area_id}")
async def rename(course_id: str, area_id: str, body: AreaPatch, store: Store) -> AreaView:
    view = await run_in_threadpool(_rename, store, course_id, area_id, body.title)
    found = next((a for a in view.areas if a.id == area_id), None)
    if found is None:  # renamed, but every topic was moved out of it
        raise HTTPException(404, "Area has no topics.")
    return found


def move_concept(store: StudyStore, course_id: str, concept_id: str, area: str) -> None:
    def change(record: dict) -> dict:
        if area not in {a["id"] for a in record.get("areas", [])}:
            raise HTTPException(404, "Area not found.")
        return {**record, "moves": {**record.get("moves", {}), concept_id: area}}

    update(store, course_id, change)
