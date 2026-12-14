"""Background grading: deterministic grades are appended at once; model grades run as bounded
asyncio tasks and resume lazily (a pending grade without a live task is restarted on read, and
set reads reconcile every attempt of the set).

A request claims its attempt synchronously on the event loop before it yields, so concurrent
requests make one provider call. Each job has an id and a frozen image list; a result is
recorded only while that job is still the attempt's current one, and photos cannot be added
while it runs. A failed model call records `grade_job.status = failed` with the error and is
retried only by an explicit `regrade`. A successful machine grade is never duplicated.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path

from fastapi.concurrency import run_in_threadpool

from lecturepilot.llm.usage_report import current_course
from lecturepilot.study.events import Graded
from lecturepilot.study.items import Item
from lecturepilot.study_api.answers import StoredAnswer, image_bytes, load_answer
from lecturepilot.study_api.attempt_meta import GradeJob, read_meta, update_meta
from lecturepilot.study_api.attempt_views import load, machine_grade
from lecturepilot.study_api.grade_settle import Settlement, settle
from lecturepilot.study_api.grade_teaching import teaching_context
from lecturepilot.study_api.grader import grade_call, graded_fields
from lecturepilot.study_api.item_wire import has_steps, printed_steps
from lecturepilot.study_api.model_seam import StudyModels
from lecturepilot.study_api.store import StudyStore, new_id, now

log = logging.getLogger(__name__)
GRADE_CONCURRENCY = 4


@dataclass(frozen=True)
class Pending:
    job_id: str
    item: Item
    answer: StoredAnswer
    directory: Path
    root: Path
    images: tuple[str, ...]
    printed: tuple[tuple[int, str, str, str], ...] = ()
    settled: Settlement | None = None  # criteria an exact check already decided
    ordered: tuple[str, ...] = ()  # a browser ordering answer: "label: text" in its order

    def load_images(self) -> list[tuple[bytes, str]]:
        return [image_bytes(self.directory, name, self.root) for name in self.images]


def append_grade(store: StudyStore, course_id: str, item: Item, attempt_id: str, fields: dict):
    met = {v["id"] for v in fields["criteria_verdicts"] if v["met"]}
    score = float(sum(c.points for c in item.private.criteria if c.id in met))
    event = store.event(Graded, course_id, item, attempt_id=attempt_id, score=score, **fields)
    store.append(course_id, event)


def prepare(
    store: StudyStore, course_id: str, attempt_id: str, *, retry: bool = False
) -> Pending | None:
    """Grade deterministically now, or return the model job to run (None: nothing to do).
    A failed job stays failed unless `retry` (an explicit regrade) asks again."""
    with store.lock(course_id):
        data = load(store, course_id)
        record = data.record(attempt_id)
        if record.committed_at is None or record.could_not_start:
            return None
        if machine_grade(data, attempt_id) is not None:
            return None
        meta = read_meta(data.paths, attempt_id)
        if meta.grade_job is not None and meta.grade_job.status == "failed" and not retry:
            return None
        paper = record.paper or meta.paper_set is not None
        if paper and (not meta.photos or record.self_marked is None):
            return None  # paper: a photo is a second opinion on a saved self-grade
        answer = load_answer(data.paths, record, paper=paper)
        item = data.item_of(record)
        settled = None if paper else settle(item, attempt_id, record.variant, answer)
        if settled is not None and settled.complete:
            append_grade(store, course_id, item, attempt_id, settled.fields())
            update_meta(data.paths, attempt_id, lambda m: setattr(m, "grade_job", None))
            return None
        images = (*answer.images, *meta.photos)
        job = GradeJob(
            status="pending",
            requested_at=now().isoformat(),
            job_id=new_id("g"),
            images=list(images),
        )
        update_meta(data.paths, attempt_id, lambda m: setattr(m, "grade_job", job))
        return Pending(
            job_id=job.job_id or "",
            item=item,
            answer=StoredAnswer() if paper else answer,  # paper is graded from the photos
            directory=data.paths.answer_dir(attempt_id),
            root=data.paths.root,
            images=images,
            printed=tuple(printed_steps(item, attempt_id)) if paper and has_steps(item) else (),
            settled=settled,
            ordered=_ordered(item, attempt_id, answer) if not paper else (),
        )


def _ordered(item: Item, attempt_id: str, answer: StoredAnswer) -> tuple[str, ...]:
    if not (answer.ordering and has_steps(item)):
        return ()
    by_id = {sid: f"{label}: {text}" for _, sid, label, text in printed_steps(item, attempt_id)}
    return tuple(by_id[sid] for sid in answer.ordering if sid in by_id)


def needs_grading(store: StudyStore, course_id: str, attempt_ids: list[str]) -> list[str]:
    """Committed attempts of a set with no machine grade whose job is missing or pending."""
    with store.lock(course_id):
        data = load(store, course_id)
        due = []
        for attempt_id in attempt_ids:
            record = data.record(attempt_id)
            if record.committed_at is None or record.could_not_start:
                continue
            meta = read_meta(data.paths, attempt_id)
            failed = meta.grade_job is not None and meta.grade_job.status == "failed"
            paper = record.paper or meta.paper_set is not None
            if paper and (not meta.photos or record.self_marked is None):
                continue
            if not failed and machine_grade(data, attempt_id) is None:
                due.append(attempt_id)
        return due


def record_result(
    store: StudyStore, course_id: str, attempt_id: str, pending: Pending, output=None, **why
):
    with store.lock(course_id):
        data = load(store, course_id)
        job = read_meta(data.paths, attempt_id).grade_job
        if job is None or job.job_id != pending.job_id:
            return  # superseded: this job's result no longer describes the attempt
        if machine_grade(data, attempt_id) is not None:
            return
        error = why.get("error")
        if output is not None:
            try:
                fields = graded_fields(output, why.get("model", ""), pending.settled)
                append_grade(store, course_id, pending.item, attempt_id, fields)
            except ValueError as invalid:  # pydantic ValidationError included
                # Recorded as a failed job (regrade retries); never re-called on every poll.
                log.warning("grade of %s could not be recorded", attempt_id)
                error = f"grade could not be recorded: {type(invalid).__name__}"
            else:
                update_meta(data.paths, attempt_id, lambda m: setattr(m, "grade_job", None))
                return
        failed = job.model_copy(update={"status": "failed", "error": (error or "failed")[:300]})
        update_meta(data.paths, attempt_id, lambda m: setattr(m, "grade_job", failed))


class GradeJobs:
    def __init__(self, models: StudyModels) -> None:
        self.models = models
        self.tasks: dict[tuple[str, str, str], asyncio.Task] = {}
        self.claimed: set[tuple[str, str, str]] = set()
        self.gate = asyncio.Semaphore(GRADE_CONCURRENCY)

    def running(self, store: StudyStore, course_id: str, attempt_id: str) -> bool:
        key = (store.user_id, course_id, attempt_id)
        task = self.tasks.get(key)
        return key in self.claimed or (task is not None and not task.done())

    async def request(
        self, store: StudyStore, course_id: str, attempt_id: str, *, retry: bool = False
    ) -> None:
        """Grade now if deterministic, else start (or keep) the background model call."""
        key = (store.user_id, course_id, attempt_id)
        if self.running(store, course_id, attempt_id):
            return
        self.claimed.add(key)  # no await between the check and the claim
        try:
            pending = await run_in_threadpool(prepare, store, course_id, attempt_id, retry=retry)
            if pending is not None:
                self.tasks[key] = asyncio.create_task(
                    self._run(store, course_id, attempt_id, pending)
                )
        finally:
            self.claimed.discard(key)

    async def resume(self, store: StudyStore, course_id: str, attempt_id: str) -> None:
        """Restart a pending job whose task is gone (process restart)."""
        await self.reconcile(store, course_id, [attempt_id])

    async def reconcile(self, store: StudyStore, course_id: str, attempt_ids: list[str]) -> None:
        """Schedule every listed attempt that still needs a grade and has no live job."""
        due = await run_in_threadpool(needs_grading, store, course_id, attempt_ids)
        for attempt_id in due:
            await self.request(store, course_id, attempt_id)

    async def regrade(self, store: StudyStore, course_id: str, attempt_id: str) -> None:
        await self.request(store, course_id, attempt_id, retry=True)

    async def wait(self) -> None:
        """Test helper: wait for every running job."""
        while running := [t for t in self.tasks.values() if not t.done()]:
            await asyncio.gather(*running, return_exceptions=True)

    async def _run(self, store, course_id, attempt_id, pending: Pending) -> None:
        current_course.set(course_id)  # usage rows name the course on every route (worksheets)
        try:
            async with self.gate:
                images = await run_in_threadpool(pending.load_images)
                teaching = await run_in_threadpool(teaching_context, store, course_id, pending.item)
                printed = list(pending.printed)
                call = grade_call(
                    pending.item,
                    pending.answer,
                    images,
                    printed,
                    pending.settled,
                    list(pending.ordered),
                    teaching,
                )
                reply = await self.models.structured.complete(call)
            args = {"output": reply.output, "model": reply.model}
        except Exception as error:  # recorded on the attempt; the task never raises
            log.warning("grading %s failed: %s", attempt_id, type(error).__name__)
            args = {"error": str(error) or type(error).__name__}
        try:
            await run_in_threadpool(record_result, store, course_id, attempt_id, pending, **args)
        except Exception:
            log.exception("could not record the grade of %s", attempt_id)
