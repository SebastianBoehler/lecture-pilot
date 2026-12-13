"""Background grading: deterministic grades are appended at once; model grades run as bounded
asyncio tasks and resume lazily (a pending grade without a live task is restarted on read).

A failed model call records `grade_job.status = failed` with the error; `regrade` clears it
and schedules again. A successful machine grade is never duplicated.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from fastapi.concurrency import run_in_threadpool

from lecturepilot.study.events import Graded
from lecturepilot.study.items import Item
from lecturepilot.study_api.answers import StoredAnswer, image_bytes
from lecturepilot.study_api.attempt_meta import GradeJob, read_meta, update_meta
from lecturepilot.study_api.attempt_views import CourseData, load, machine_grade
from lecturepilot.study_api.grader import deterministic, grade_call, graded_fields
from lecturepilot.study_api.model_seam import StudyCall, StudyModels
from lecturepilot.study_api.store import StudyStore, now, read_json

log = logging.getLogger(__name__)
GRADE_CONCURRENCY = 4


@dataclass
class Pending:
    call: StudyCall
    item: Item


def _answer(data: CourseData, attempt_id: str) -> StoredAnswer:
    raw = read_json(data.paths.answer_dir(attempt_id) / "answer.json")
    return StoredAnswer.model_validate(raw) if raw is not None else StoredAnswer()


def append_grade(store: StudyStore, course_id: str, item: Item, attempt_id: str, fields: dict):
    met = {v["id"] for v in fields["criteria_verdicts"] if v["met"]}
    score = float(sum(c.points for c in item.private.criteria if c.id in met))
    event = store.event(Graded, course_id, item, attempt_id=attempt_id, score=score, **fields)
    store.append(course_id, event)


def prepare(store: StudyStore, course_id: str, attempt_id: str) -> Pending | None:
    """Grade deterministically now, or return the model call to make (None: nothing to do)."""
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        if record.committed_at is None or record.could_not_start:
            return None
        if machine_grade(data, attempt_id) is not None:
            return None
        item = data.item_of(record)
        meta = read_meta(data.paths, attempt_id)
        answer = _answer(data, attempt_id)
        if meta.paper_set is not None and not meta.photos:
            return None  # paper without a photo: the self-grade stands alone (unverified)
        if not meta.paper_set:
            fields = deterministic(item, attempt_id, record.variant, answer)
            if fields is not None:
                append_grade(store, course_id, item, attempt_id, fields)
                update_meta(data.paths, attempt_id, lambda m: setattr(m, "grade_job", None))
                return None
        directory = data.paths.answer_dir(attempt_id)
        images = [image_bytes(directory, name) for name in [*answer.images, *meta.photos]]
        if meta.paper_set:
            answer = StoredAnswer(markdown="")  # paper answers are graded from the photos
        call = grade_call(item, answer, images)

        def pending(m):
            m.grade_job = GradeJob(status="pending", requested_at=now().isoformat())

        update_meta(data.paths, attempt_id, pending)
        return Pending(call=call, item=item)


def record_result(
    store: StudyStore, course_id: str, attempt_id: str, item: Item, output=None, model="", error=""
):
    with store.lock(course_id):
        data = load(store, course_id)
        if machine_grade(data, attempt_id) is not None:
            return
        if output is not None:
            append_grade(store, course_id, item, attempt_id, graded_fields(output, model))
            update_meta(data.paths, attempt_id, lambda m: setattr(m, "grade_job", None))
            return

        def failed(m):
            m.grade_job = GradeJob(
                status="failed", requested_at=now().isoformat(), error=error[:300] or "failed"
            )

        update_meta(data.paths, attempt_id, failed)


class GradeJobs:
    def __init__(self, models: StudyModels) -> None:
        self.models = models
        self.tasks: dict[tuple[str, str, str], asyncio.Task] = {}
        self.gate = asyncio.Semaphore(GRADE_CONCURRENCY)

    def running(self, store: StudyStore, course_id: str, attempt_id: str) -> bool:
        task = self.tasks.get((store.user_id, course_id, attempt_id))
        return task is not None and not task.done()

    async def request(self, store: StudyStore, course_id: str, attempt_id: str) -> None:
        """Grade now if deterministic, else start (or keep) the background model call."""
        if self.running(store, course_id, attempt_id):
            return
        pending = await run_in_threadpool(prepare, store, course_id, attempt_id)
        if pending is None:
            return
        key = (store.user_id, course_id, attempt_id)
        self.tasks[key] = asyncio.create_task(self._run(store, course_id, attempt_id, pending))

    async def resume(self, store: StudyStore, course_id: str, attempt_id: str) -> None:
        """Restart a pending job whose task is gone (process restart)."""
        meta = await run_in_threadpool(read_meta, store.paths(course_id), attempt_id)
        if meta.grade_job and meta.grade_job.status == "pending":
            await self.request(store, course_id, attempt_id)

    async def regrade(self, store: StudyStore, course_id: str, attempt_id: str) -> None:
        if self.running(store, course_id, attempt_id):
            return
        paths = await run_in_threadpool(store.paths, course_id)
        await run_in_threadpool(
            update_meta, paths, attempt_id, lambda m: setattr(m, "grade_job", None)
        )
        await self.request(store, course_id, attempt_id)

    async def wait(self) -> None:
        """Test helper: wait for every running job."""
        while running := [t for t in self.tasks.values() if not t.done()]:
            await asyncio.gather(*running, return_exceptions=True)

    async def _run(self, store, course_id, attempt_id, pending: Pending) -> None:
        try:
            async with self.gate:
                reply = await self.models.structured.complete(pending.call)
            args = {"output": reply.output, "model": reply.model}
        except Exception as error:  # recorded on the attempt; the task never raises
            log.warning("grading %s failed: %s", attempt_id, type(error).__name__)
            args = {"error": str(error) or type(error).__name__}
        try:
            await run_in_threadpool(
                record_result, store, course_id, attempt_id, pending.item, **args
            )
        except Exception:
            log.exception("could not record the grade of %s", attempt_id)
