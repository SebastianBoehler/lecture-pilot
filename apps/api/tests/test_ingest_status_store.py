"""Status writes never let an older snapshot land over a newer one."""

import threading
import time

from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.study.ingest import status_store
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import IngestStatus

from ingest_helpers import make_course


def test_a_slow_earlier_save_cannot_overwrite_the_final_state(tmp_path, monkeypatch):
    layout, course_id = make_course(tmp_path)
    paths = KnowledgePaths(StorageLayout(tmp_path), course_id)
    paths.status.parent.mkdir(parents=True, exist_ok=True)
    status = IngestStatus(course_id=course_id, state="running")
    real_write = status_store.atomic_write_json
    first = threading.Event()

    def slow_once(path, payload):
        if not first.is_set():
            first.set()
            time.sleep(0.2)  # a cancelled task's save still running in its worker thread
        real_write(path, payload)

    monkeypatch.setattr(status_store, "atomic_write_json", slow_once)
    worker = threading.Thread(target=status_store.write_status, args=(paths, status))
    worker.start()
    first.wait()
    status.state = "failed"
    status_store.write_status(paths, status)
    worker.join()
    assert status_store.read_status(paths).state == "failed"


def test_late_material_change_survives_job_progress_and_finish(tmp_path):
    paths = KnowledgePaths(*make_course(tmp_path))
    status = IngestStatus(course_id=paths.course_id, state="running", job_id="a")
    status_store.write_status(paths, status)
    status_store.mark_stale(paths)
    status_store.write_status(paths, status)
    status.state = "succeeded"
    status_store.write_status(paths, status)
    assert status_store.read_status(paths).stale
    status.job_id = "b"
    status.state = "running"
    status_store.write_status(paths, status)
    assert not status_store.read_status(paths).stale


async def test_progress_write_does_not_read_mutating_job_state(tmp_path, monkeypatch):
    import asyncio

    from lecturepilot.study.ingest import service
    from lecturepilot.study.ingest.calls import OfflineModel
    from lecturepilot.study.ingest.records import StepStatus

    paths = KnowledgePaths(*make_course(tmp_path))
    engine = service.IngestionService(paths.layout, OfflineModel)
    status = IngestStatus(course_id=paths.course_id, state="running", job_id="a")
    status.steps["test"] = StepStatus(calls=1)
    job = engine._job(paths, status, OfflineModel(), offline=False)
    entered, resume = threading.Event(), threading.Event()

    def paused_write(paths, saved):
        entered.set()
        assert resume.wait(5)
        status_store.write_status(paths, saved)

    monkeypatch.setattr(service, "write_status", paused_write)
    task = asyncio.create_task(job.save())
    assert await asyncio.to_thread(entered.wait, 5)
    status.steps["test"].calls = 2
    resume.set()
    await task
    assert status_store.read_status(paths).steps["test"].calls == 1


async def test_offline_rebuild_never_publishes_scratch_status(tmp_path, monkeypatch):
    from lecturepilot.study.ingest import service
    from lecturepilot.study.ingest.calls import OfflineModel

    paths = KnowledgePaths(*make_course(tmp_path))
    status = IngestStatus(course_id=paths.course_id, state="succeeded", job_id="old")
    status_store.write_status(paths, status)

    async def rebuild(job):
        await job.save()
        assert status_store.read_status(paths) == status
        status_store.mark_stale(paths)
        return "revision"

    monkeypatch.setattr(service, "run_pipeline", rebuild)
    engine = service.IngestionService(paths.layout, OfflineModel)
    await engine._rebuild(paths)
    saved = status_store.read_status(paths)
    assert saved.stale and saved.job_id == "old" and saved.revision == "revision"


async def test_setup_failure_is_reported_for_claimed_job(tmp_path):
    from lecturepilot.study.ingest.service import IngestionService

    def unavailable():
        raise RuntimeError("missing provider")

    layout, course_id = make_course(tmp_path)
    engine = IngestionService(layout, unavailable)
    await engine.start_ingestion(course_id)
    result = await engine.wait(course_id)
    assert result.state == "failed" and result.error == "missing provider"


async def test_failed_batch_closes_units_cancelled_before_their_turn(monkeypatch):
    import asyncio
    import inspect

    import pytest

    from lecturepilot.study.ingest import jobs

    async def fail():
        raise ValueError("failed unit")

    monkeypatch.setattr(jobs, "UNIT_CONCURRENCY", 1)
    batch = [fail(), asyncio.sleep(5), asyncio.sleep(5)]
    with pytest.raises(ValueError, match="failed unit"):
        await jobs.bounded(batch)
    assert all(inspect.getcoroutinestate(unit) == inspect.CORO_CLOSED for unit in batch)
