"""Service API for course ingestion. HTTP routes and UI wire to these functions later.

`start_ingestion` schedules one background job per course inside a shared generation slot and
returns at once; `ingestion_status` reports per-step and per-file progress with call and token
counts. Owner edits write overrides and immediately rebuild the snapshot from saved artifacts
(no model calls); work that needs the model is done by the next `start_ingestion`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.courses.course_store import read_course
from lecturepilot.llm.generation_slots import background_generation_slot
from lecturepilot.study.ingest.artifacts import ArtifactStore
from lecturepilot.study.ingest.calls import OfflineModel, StepRunner, finish_write
from lecturepilot.study.ingest.jobs import Job
from lecturepilot.study.ingest.model_client import IngestModel
from lecturepilot.study.ingest.overrides import read_overrides, update_overrides
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.pipeline import run_pipeline
from lecturepilot.study.ingest.records import IngestStatus, Overrides, RoleOverride
from lecturepilot.study.ingest.sealed_extraction import SealedRunner
from lecturepilot.study.ingest.snapshot_store import read_materials, read_snapshot
from lecturepilot.study.ingest.status_store import (
    mark_stale,
    read_status,
    record_rebuild,
    uploads_fingerprint,
    write_status,
)
from lecturepilot.study.ingest.visibility import PublicKnowledge, public_knowledge
from lecturepilot.study.knowledge import KnowledgeSnapshot, MaterialRole


Guard = Callable[[], AbstractContextManager]


class NothingBuilt(RuntimeError):
    pass


class IngestionService:
    def __init__(
        self, layout: StorageLayout, model_factory: Callable[[], IngestModel], *, app=None
    ) -> None:
        self.layout = layout
        self.model_factory = model_factory
        self.app = app if app is not None else SimpleNamespace(state=SimpleNamespace())
        self._jobs: dict[str, asyncio.Task] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._starting: dict[str, asyncio.Lock] = {}

    def _paths(self, course_id: str) -> KnowledgePaths:
        read_course(self.layout, course_id)
        return KnowledgePaths(self.layout, course_id)

    def has_live_job(self, course_id: str) -> bool:
        """A status file saying `running` without a live job here was interrupted (restart)."""
        task = self._jobs.get(course_id)
        return task is not None and not task.done()

    async def start_ingestion(self, course_id: str) -> IngestStatus:
        paths = await asyncio.to_thread(self._paths, course_id)
        async with self._starting.setdefault(course_id, asyncio.Lock()):  # one claim at a time
            if not self.has_live_job(course_id):
                status = IngestStatus(
                    course_id=course_id,
                    state="running",
                    job_id=uuid4().hex,
                    started_at=datetime.now(UTC).isoformat(),
                    revision=(await asyncio.to_thread(read_status, paths)).revision,
                )
                await finish_write(asyncio.to_thread(write_status, paths, status))
                self._jobs[course_id] = asyncio.create_task(self._full_run(paths, status))
        return await asyncio.to_thread(read_status, paths)

    async def wait(self, course_id: str) -> IngestStatus:
        task = self._jobs.get(course_id)
        if task is not None:
            await asyncio.shield(task)
        return await self.ingestion_status(course_id)

    async def ingestion_status(self, course_id: str) -> IngestStatus:
        return await asyncio.to_thread(read_status, await asyncio.to_thread(self._paths, course_id))

    async def knowledge_snapshot(self, course_id: str) -> KnowledgeSnapshot | None:
        """Server-side snapshot including private item data. Never send it to a browser."""
        paths = await asyncio.to_thread(self._paths, course_id)
        return await asyncio.to_thread(read_snapshot, paths)

    async def public_knowledge(self, course_id: str) -> PublicKnowledge:
        paths = await asyncio.to_thread(self._paths, course_id)
        snapshot, materials = await asyncio.gather(
            asyncio.to_thread(read_snapshot, paths), asyncio.to_thread(read_materials, paths)
        )
        return public_knowledge(course_id, snapshot, materials)

    async def set_material_role(
        self,
        course_id: str,
        path: str,
        role: MaterialRole,
        pairs_with: str | None = None,
        *,
        guard: Guard | None = None,
    ) -> IngestStatus:
        def change(o: Overrides) -> None:
            o.roles[path] = RoleOverride(role=role, pairs_with=pairs_with)

        return await self._owner_edit(course_id, change, guard)

    async def set_seal(
        self, course_id: str, path: str, sealed: bool, *, guard: Guard | None = None
    ) -> IngestStatus:
        return await self._owner_edit(course_id, lambda o: o.seals.__setitem__(path, sealed), guard)

    async def flag_item(self, course_id: str, item_id: str, reason: str) -> IngestStatus:
        return await self._owner_edit(
            course_id, lambda o: o.item_flags.__setitem__(item_id, reason[:200] or "flagged")
        )

    async def rename_concept(self, course_id: str, concept_id: str, title: str) -> IngestStatus:
        if not title.strip():
            raise ValueError("A concept title cannot be empty.")
        return await self._owner_edit(
            course_id, lambda o: o.concept_titles.__setitem__(concept_id, title.strip()[:200])
        )

    async def set_not_examined(
        self, course_id: str, concept_id: str, not_examined: bool
    ) -> IngestStatus:
        """The owner says a concept is not examined: its exam weight becomes 0."""
        return await self._owner_edit(
            course_id, lambda o: o.concepts_not_examined.__setitem__(concept_id, not_examined)
        )

    async def merge_concepts(self, course_id: str, source_id: str, into_id: str) -> IngestStatus:
        if source_id == into_id:
            raise ValueError("A concept cannot be merged into itself.")
        return await self._owner_edit(
            course_id, lambda o: o.concept_merges.__setitem__(source_id, into_id)
        )

    async def _owner_edit(self, course_id: str, change, guard: Guard | None = None) -> IngestStatus:
        """`guard` is entered around the override write (e.g. a lock plus an unseal check), so
        a refused edit persists nothing."""
        paths = await asyncio.to_thread(self._paths, course_id)

        def write() -> None:
            with guard() if guard is not None else nullcontext():
                update_overrides(paths, change)

        await asyncio.to_thread(write)
        running = self._jobs.get(course_id)
        if running is None or running.done():
            await self._rebuild(paths)
        return await asyncio.to_thread(mark_stale, paths)

    def _lock(self, course_id: str) -> asyncio.Lock:
        return self._locks.setdefault(course_id, asyncio.Lock())

    async def _full_run(self, paths: KnowledgePaths, status: IngestStatus) -> None:
        async with background_generation_slot(self.app), self._lock(paths.course_id):
            start_overrides = await asyncio.to_thread(read_overrides, paths)
            try:
                start_uploads = await asyncio.to_thread(uploads_fingerprint, paths)
                job = await asyncio.to_thread(
                    self._job, paths, status, self.model_factory(), offline=False
                )
                revision = await run_pipeline(job)
                if revision is None:
                    raise NothingBuilt(
                        "No concepts or items could be built yet; see the per-file errors."
                    )
                changed = await asyncio.to_thread(uploads_fingerprint, paths) != start_uploads
                status.revision, status.state, status.stale = revision, "succeeded", changed
            except Exception as exc:  # recorded for the owner; the task never raises
                status.state, status.error = "failed", str(exc)[:500] or type(exc).__name__
            status.finished_at = datetime.now(UTC).isoformat()
            await finish_write(asyncio.to_thread(write_status, paths, status))
        if await asyncio.to_thread(read_overrides, paths) != start_overrides:
            await self._rebuild(paths)

    async def _rebuild(self, paths: KnowledgePaths) -> None:
        """Apply owner overrides from saved artifacts only; never calls a model."""
        async with self._lock(paths.course_id):
            scratch = IngestStatus(course_id=paths.course_id, files={})
            job = await asyncio.to_thread(self._job, paths, scratch, OfflineModel(), offline=True)
            revision = await run_pipeline(job)
            await asyncio.to_thread(record_rebuild, paths, revision, scratch.seal_decision_pending)

    def _job(self, paths, status: IngestStatus, model, *, offline: bool) -> Job:
        store = ArtifactStore(paths)

        saves = asyncio.Lock()

        async def save() -> None:
            if offline:
                return
            async with saves:
                # Copy before handing work to a thread: sibling units mutate these counters.
                await finish_write(
                    asyncio.to_thread(write_status, paths, status.model_copy(deep=True))
                )

        runner = StepRunner(model, store, status.steps, on_change=save)
        cache_only = StepRunner(OfflineModel(), store, {})
        sealed = SealedRunner(model, store, status.steps, on_change=save)
        course = read_course(self.layout, paths.course_id)
        return Job(
            paths,
            runner,
            cache_only,
            status,
            save,
            offline=offline,
            sealed=sealed,
            language=course.language,
            course_title=course.title,
        )
