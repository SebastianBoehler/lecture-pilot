"""Knowledge and ingestion routes (`/courses/{course_id}/knowledge`)."""

from __future__ import annotations

from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool

from lecturepilot.study.events import ItemFlagged
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.service import IngestionService
from lecturepilot.study.ingest.status_store import read_status
from lecturepilot.study_api.concept_views import bank, concepts_view
from lecturepilot.study_api.area_store import assignment, read_areas
from lecturepilot.study_api.context import study_store
from lecturepilot.study_api.knowledge_models import (
    ConceptPatch,
    ConceptsView,
    ConceptView,
    FlagBody,
    IngestionView,
    ItemsView,
    MaterialPatch,
    MaterialView,
    MergeBody,
)
from lecturepilot.study_api.knowledge_views import ingest_cost, ingestion_view
from lecturepilot.study_api.page_access import PageView, page_image, page_view, search_pages
from lecturepilot.study_api.page_access import SearchView
from lecturepilot.study_api.plan_entries import course_plan
from lecturepilot.study_api.routes_areas import move_concept
from lecturepilot.study_api.unseal_policy import unseal_guard
from lecturepilot.study_api.store import StudyStore

router = APIRouter(prefix="/courses/{course_id}/knowledge")
Store = Annotated[StudyStore, Depends(study_store)]


def ingestion(request: Request) -> IngestionService:
    return request.app.state.ingestion


Ingestion = Annotated[IngestionService, Depends(ingestion)]


def _view(request: Request, store: StudyStore, course_id: str) -> IngestionView:
    paths = KnowledgePaths(store.layout, store.course(course_id).id)
    cost = ingest_cost(request.app.state.model_usage.path, course_id)
    live = request.app.state.ingestion.has_live_job(course_id)
    return ingestion_view(
        read_status(paths), store.materials(course_id), store.snapshot(course_id), cost, live=live
    )


@router.get("/status")
def status(course_id: str, request: Request, store: Store) -> IngestionView:
    return _view(request, store, course_id)


@router.post("/ingest", status_code=202)
async def ingest(
    course_id: str, request: Request, store: Store, service: Ingestion
) -> IngestionView:
    current = await run_in_threadpool(_view, request, store, course_id)
    if current.seal_decision_pending:
        raise HTTPException(409, "Decide whether to seal the past exam before building again.")
    await service.start_ingestion(course_id)
    return await run_in_threadpool(_view, request, store, course_id)


@router.patch("/materials/{path:path}")
async def patch_material(
    course_id: str,
    path: str,
    body: MaterialPatch,
    request: Request,
    store: Store,
    service: Ingestion,
) -> MaterialView:
    fields = body.model_dump(exclude_unset=True)
    if len(fields) != 1:
        raise HTTPException(422, "Send exactly one of role, pairs_with or sealed.")
    view = await run_in_threadpool(_view, request, store, course_id)
    current = next((f for f in view.files if f.path == path), None)
    if current is None:
        raise HTTPException(404, "This file is not part of this course.")
    if current.role is None or current.status == "failed":
        raise HTTPException(409, "This file has not been built yet. Fix it and build again first.")
    if "sealed" in fields and body.sealed is None:
        raise HTTPException(422, "sealed must be true or false.")
    # Any edit of a sealed file (its role, its pairing, or unsealing it) can remove it from the
    # sealed set, so it is checked and written under the course lock.
    guard = None
    if current.sealed and fields != {"sealed": True}:
        guard = partial(unseal_guard, store, course_id)
    if "role" in fields:
        await service.set_material_role(course_id, path, body.role, current.pairs_with, guard=guard)
    elif "pairs_with" in fields:
        partner = body.pairs_with
        if partner is not None and partner not in {f.path for f in view.files} - {path}:
            raise HTTPException(422, "pairs_with must name another file of this course.")
        await service.set_material_role(course_id, path, current.role, partner, guard=guard)
    else:
        await service.set_seal(course_id, path, body.sealed, guard=guard)
    view = await run_in_threadpool(_view, request, store, course_id)
    return next(f for f in view.files if f.path == path)


def _concepts(store: StudyStore, course_id: str) -> ConceptsView:
    snapshot = store.require_snapshot(course_id)
    state = store.state(course_id)
    paths = store.paths(course_id)
    lessons = {c.id for c in snapshot.concepts if paths.lesson(c.id).is_file()}
    view = concepts_view(snapshot, state, course_plan(store, course_id), lessons)
    areas = assignment(read_areas(store, course_id))
    for concept in view.concepts:
        concept.area_id = areas.get(concept.id)
    return view


def concept_weights(store: StudyStore, course_id: str) -> dict[str, float]:
    concepts = store.require_snapshot(course_id).concepts
    total = sum(c.exam_weight for c in concepts)
    return {c.id: c.exam_weight / total if total else 0.0 for c in concepts}


def _concept(store: StudyStore, course_id: str, concept_id: str) -> ConceptView:
    found = next((c for c in _concepts(store, course_id).concepts if c.id == concept_id), None)
    if found is None:
        raise HTTPException(404, "Concept not found.")
    return found


@router.get("/concepts")
def concepts(course_id: str, store: Store) -> ConceptsView:
    return _concepts(store, course_id)


@router.patch("/concepts/{concept_id}")
async def patch_concept(
    course_id: str, concept_id: str, body: ConceptPatch, store: Store, service: Ingestion
) -> ConceptView:
    fields = body.model_dump(exclude_unset=True)
    if len(fields) != 1 or None in fields.values():
        raise HTTPException(422, "Send exactly one of title, not_examined or area_id.")
    await run_in_threadpool(_concept, store, course_id, concept_id)
    try:
        if "area_id" in fields:
            await run_in_threadpool(move_concept, store, course_id, concept_id, body.area_id)
        elif "title" in fields:
            await service.rename_concept(course_id, concept_id, body.title)
        else:
            await service.set_not_examined(course_id, concept_id, body.not_examined)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return await run_in_threadpool(_concept, store, course_id, concept_id)


@router.post("/concepts/merge")
async def merge(course_id: str, body: MergeBody, store: Store, service: Ingestion) -> ConceptView:
    ids = {c.id for c in (await run_in_threadpool(_concepts, store, course_id)).concepts}
    if body.into not in ids or any(source not in ids for source in body.from_):
        raise HTTPException(404, "Concept not found.")
    try:
        for source in body.from_:
            await service.merge_concepts(course_id, source, body.into)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return await run_in_threadpool(_concept, store, course_id, body.into)


@router.get("/items")
def items(
    course_id: str, store: Store, concept_id: Annotated[str | None, Query()] = None
) -> ItemsView:
    snapshot = store.require_snapshot(course_id)
    state = store.state(course_id)
    return ItemsView(items=bank(snapshot, state, store.materials(course_id), concept_id))


def _flag_event(store: StudyStore, course_id: str, item_id: str, reason: str) -> None:
    with store.lock(course_id):
        item = store.item(course_id, item_id)
        if item.status == "sealed":
            raise HTTPException(404, "Item not found.")
        store.append(course_id, store.event(ItemFlagged, course_id, item, reason=reason))


@router.post("/items/{item_id}/flag", status_code=204)
async def flag(
    course_id: str, item_id: str, body: FlagBody, store: Store, service: Ingestion
) -> Response:
    await run_in_threadpool(_flag_event, store, course_id, item_id, body.reason.strip())
    await service.flag_item(course_id, item_id, body.reason.strip())
    return Response(status_code=204)


@router.get("/pages/{digest}/{page}")
def page(course_id: str, digest: str, page: int, store: Store) -> PageView:
    return page_view(store, course_id, digest, page)


@router.get("/pages/{digest}/{page}/image")
def image(course_id: str, digest: str, page: int, store: Store) -> Response:
    data = page_image(store, course_id, digest, page)
    return Response(
        data, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"}
    )


@router.get("/search")
def search(
    course_id: str, store: Store, q: Annotated[str, Query(min_length=2, max_length=200)]
) -> SearchView:
    return search_pages(store, course_id, q)
