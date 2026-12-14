"""Lesson pages on demand: generated in bounded background tasks, served from course files.

`lessons/<concept>.json` holds the status (`generating | ready | failed`), and on success
the generation time, sources, item ids, knowledge revision and review. A `generating` status
without a live task (e.g. after a restart) starts the task again on the next read. A
failure stays visible until `regenerate`. A `request` (the learner's wish for a rewrite)
travels in the status file from `regenerate` to the generation and stays with the result.
Every lesson is checked, and repaired once if needed, before it is saved (`lesson_review`);
a failed check fails the generation. A ready lesson is served only while it is current:
the knowledge revision it was written from, every source page it cites still open (not
sealed, not private), and every embedded check the same active, unflagged item revision.
Otherwise the read regenerates it (202). A generation whose inputs changed while the model
ran is not saved; the next read starts again.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from fastapi.concurrency import run_in_threadpool

from lecturepilot.core.durable_files import atomic_write_text
from lecturepilot.study_api.lesson_review import repair_call, review_call
from lecturepilot.study_api.lessons import lesson_call, lesson_inputs
from lecturepilot.study_api.model_seam import StudyModels
from lecturepilot.study_api.page_access import open_materials
from lecturepilot.study_api.store import StudyStore, now, read_json, write_json

log = logging.getLogger(__name__)
LESSON_CONCURRENCY = 3
LESSON_FORMAT = 3  # bump when the stored lesson shape changes; older lessons regenerate
# 3: every lesson is checked (and repaired once) before it is served


def read_status(store: StudyStore, course_id: str, concept_id: str) -> dict | None:
    meta = read_json(store.paths(course_id).lesson_meta(concept_id))
    return meta if isinstance(meta, dict) else None


def is_current(store: StudyStore, course_id: str, meta: dict) -> bool:
    snapshot = store.require_snapshot(course_id)
    if meta.get("format") != LESSON_FORMAT or meta.get("knowledge_revision") != snapshot.revision:
        return False
    visible = {m.digest for m in open_materials(store, course_id) if m.role != "past_exam"}
    if any(s.get("material_digest") not in visible for s in meta.get("sources", [])):
        return False
    state = store.state(course_id)
    usable = {
        (i.id, i.revision)
        for i in snapshot.items
        if i.status == "active" and not state.is_flagged(i.id, i.revision)
    }
    revisions = meta.get("item_revisions") or {}
    return all(
        (item_id, revisions.get(item_id)) in usable
        if item_id in revisions
        else any(u[0] == item_id for u in usable)
        for item_id in meta.get("item_ids", [])
    )


def mark_generating(store: StudyStore, course_id: str, concept_id: str, request: str = "") -> None:
    """`request`: the learner's wish for the new version, kept until it is written."""
    lesson_inputs(store, course_id, concept_id)  # 404/409 before anything is scheduled
    meta = {"status": "generating", **({"request": request} if request else {})}
    write_json(store.paths(course_id).lesson_meta(concept_id), meta)


@dataclass
class LessonJobs:
    tasks: dict[tuple[str, str], asyncio.Task] = field(default_factory=dict)
    _slots: asyncio.Semaphore | None = None

    def running(self, course_id: str, concept_id: str) -> bool:
        task = self.tasks.get((course_id, concept_id))
        return task is not None and not task.done()

    def start(
        self, models: StudyModels, store: StudyStore, course_id: str, concept_id: str
    ) -> None:
        if self.running(course_id, concept_id):
            return
        task = asyncio.create_task(self._generate(models, store, course_id, concept_id))
        self.tasks[(course_id, concept_id)] = task

    async def wait(self) -> None:
        pending = [t for t in self.tasks.values() if not t.done()]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    async def _generate(
        self, models: StudyModels, store: StudyStore, course_id: str, concept_id: str
    ) -> None:
        if self._slots is None:
            self._slots = asyncio.Semaphore(LESSON_CONCURRENCY)
        paths = await run_in_threadpool(store.paths, course_id)
        meta_path = paths.lesson_meta(concept_id)
        async with self._slots:
            try:
                marked = await run_in_threadpool(read_status, store, course_id, concept_id)
                request = str((marked or {}).get("request") or "")
                inputs = await run_in_threadpool(
                    lesson_inputs, store, course_id, concept_id, request
                )
                reply = await models.structured.complete(lesson_call(inputs))
                written = reply.output["markdown"]
                review = await models.structured.complete(review_call(inputs, written))
                problems = review.output["problems"]
                if problems:
                    reply = await models.structured.complete(repair_call(inputs, written, problems))
            except Exception as error:  # surfaced to the reader as a failed generation
                log.warning("lesson %s/%s failed: %s", course_id, concept_id, error)
                failed = {"status": "failed", "error": str(error)[:300] or "Generation failed."}
                if request:
                    failed["request"] = request  # a retry still honours it
                await run_in_threadpool(write_json, meta_path, failed)
                return
        output = reply.output
        meta = {
            "status": "ready",
            "generated_at": now().isoformat(),
            "sources": output["sources"],
            "item_ids": output["item_ids"],
            "item_revisions": {
                i: inputs.candidates[i].revision
                for i in output["item_ids"]
                if i in inputs.candidates
            },
            "knowledge_revision": inputs.revision,
            "format": LESSON_FORMAT,
            "model": reply.model,
            "review": {
                "model": review.model,
                "problems": len(problems),
                "repaired": bool(problems),
            },
            **({"request": request} if request else {}),
        }
        if not await run_in_threadpool(is_current, store, course_id, meta):
            log.info("lesson %s/%s: inputs changed during generation", course_id, concept_id)
            return  # status stays `generating` without a task: the next read starts again
        lesson_path = paths.lesson(concept_id)
        await run_in_threadpool(atomic_write_text, lesson_path, output["markdown"])
        await run_in_threadpool(write_json, meta_path, meta)
