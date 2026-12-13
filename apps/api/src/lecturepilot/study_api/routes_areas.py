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
    inputs_key,
    is_current,
    update,
)
from lecturepilot.study_api.context import StudyServices, services, study_store
from lecturepilot.study_api.item_wire import Wire
from lecturepilot.study_api.job_records import new_generation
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


def _claim(store: StudyStore, course_id: str, running: bool, restart: bool = False):
    """The current areas, GENERATING, or the id of a newly claimed generation (atomic)."""
    require_no_exam_conditions(store, course_id, "Subject areas")
    snapshot = store.require_snapshot(course_id)
    language = store.course(course_id).language
    ids = {c.id for c in snapshot.concepts}
    key = inputs_key(snapshot.concepts, language)
    outcome: dict = {}

    def change(record: dict) -> dict | None:
        if not restart and is_current(record, ids, language):
            outcome["ready"] = True
        elif running:
            outcome["busy"] = True
        elif not restart and record.get("status") == "failed" and record.get("inputs_key") == key:
            outcome["failed"] = record.get("error")
        else:
            outcome["generation"] = new_generation()
            return {**record, "status": "generating", "generation": outcome["generation"],
                    "inputs_key": key}  # fmt: skip
        return None

    record = update(store, course_id, change)
    if "ready" in outcome:
        return areas_view(store, course_id, record)
    if "failed" in outcome:
        raise HTTPException(502, {"code": "areas_failed", "error": outcome["failed"]})
    return outcome.get("generation", GENERATING)


async def _generate(models: StudyModels, store: StudyStore, course_id: str, generation: str):
    def publish(fields) -> None:
        def change(previous: dict) -> dict | None:
            if previous.get("generation") != generation:
                return None  # superseded by a later claim
            return {**previous, **fields(previous)}

        update(store, course_id, change)

    try:

        def inputs():
            snapshot = store.require_snapshot(course_id)
            return list(snapshot.concepts), store.course(course_id).language

        concepts, language = await run_in_threadpool(inputs)
        fresh, model = await build_areas(models, concepts, language)
    except Exception as error:  # surfaced to the reader as a failed generation
        log.warning("areas %s failed: %s", course_id, error)
        message = str(error)[:300] or "Generation failed."
        await run_in_threadpool(publish, lambda _: {"status": "failed", "error": message})
        return

    def ready(previous: dict) -> dict:
        areas, moves = carry_owner_edits(fresh, previous)
        return {
            "status": "ready",
            "format": AREAS_FORMAT,
            "language": language,
            "generated_at": now().isoformat(),
            "model": model,
            "error": None,
            "areas": areas,
            "moves": moves,
        }

    await run_in_threadpool(publish, ready)


def _start(study: StudyServices, store: StudyStore, course_id: str, generation: str) -> None:
    work = lambda: _generate(study.models, store, course_id, generation)  # noqa: E731
    study.areas.start(course_id, KEY, work)


@router.get("", response_model=None)
async def areas(course_id: str, store: Store, study: Services):
    async with study.areas.lock(course_id, KEY):
        running = study.areas.running(course_id, KEY)
        found = await run_in_threadpool(_claim, store, course_id, running)
        if isinstance(found, str):
            _start(study, store, course_id, found)
    if isinstance(found, AreasView):
        return found
    return JSONResponse(GENERATING, status_code=202)


@router.post("/regenerate", status_code=202)
async def regenerate(course_id: str, store: Store, study: Services) -> dict:
    async with study.areas.lock(course_id, KEY):
        running = study.areas.running(course_id, KEY)
        found = await run_in_threadpool(_claim, store, course_id, running, True)
        if isinstance(found, str):
            _start(study, store, course_id, found)
    return GENERATING


def _rename(store: StudyStore, course_id: str, area: str, title: str) -> AreaView:
    require_no_exam_conditions(store, course_id, "Subject areas")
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

    view = areas_view(store, course_id, update(store, course_id, change))
    found = next((a for a in view.areas if a.id == area), None)
    # An area whose topics were all moved out keeps its new title for later moves back.
    return found or AreaView(
        id=area, title=title, exam_weight=0, concept_count=0, order=len(view.areas)
    )


@router.patch("/{area_id}")
async def rename(course_id: str, area_id: str, body: AreaPatch, store: Store) -> AreaView:
    return await run_in_threadpool(_rename, store, course_id, area_id, body.title)


def move_concept(store: StudyStore, course_id: str, concept_id: str, area: str) -> None:
    require_no_exam_conditions(store, course_id, "Subject areas")

    def change(record: dict) -> dict:
        if area not in {a["id"] for a in record.get("areas", [])}:
            raise HTTPException(404, "Area not found.")
        return {**record, "moves": {**record.get("moves", {}), concept_id: area}}

    update(store, course_id, change)
