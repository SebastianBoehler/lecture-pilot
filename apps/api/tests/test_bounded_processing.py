from __future__ import annotations

import time
import os

import lecturepilot.sources.bounded_processing as bounded_processing


def _burn_cpu(seconds: float) -> tuple[int, float]:
    started = time.process_time()
    while time.process_time() - started < seconds:
        pass
    return os.getpid(), time.process_time() - started


def test_each_bounded_task_gets_its_own_cpu_budget(monkeypatch) -> None:
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "true")
    monkeypatch.setenv("LECTUREPILOT_PROCESSING_WORKERS", "1")
    monkeypatch.setenv("LECTUREPILOT_PROCESSING_CPU_SECONDS", "1")
    monkeypatch.setenv("LECTUREPILOT_PROCESSING_TIMEOUT_SECONDS", "5")
    bounded_processing._executor = None

    try:
        first = bounded_processing.run_bounded(_burn_cpu, 0.75)
        second = bounded_processing.run_bounded(_burn_cpu, 0.75)
    finally:
        executor = bounded_processing._executor
        bounded_processing._executor = None
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)

    assert first[1] >= 0.75
    assert second[1] >= 0.75
    assert first[0] != second[0]


def test_concurrent_first_submissions_share_a_single_pool(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading

    started, resume = threading.Event(), threading.Event()
    created = []

    def create(**kwargs):
        pool = object()
        created.append(pool)
        started.set()
        assert resume.wait(5)
        return pool

    monkeypatch.setattr(bounded_processing, "_executor", None)
    monkeypatch.setattr(bounded_processing, "ProcessPoolExecutor", create)
    with ThreadPoolExecutor(max_workers=2) as threads:
        first = threads.submit(bounded_processing._pool)
        assert started.wait(5)
        second = threads.submit(bounded_processing._pool)
        resume.set()
        assert first.result() is second.result()
    assert len(created) == 1


def test_second_failure_from_old_pool_does_not_shut_down_replacement(monkeypatch):
    from unittest.mock import Mock

    broken, replacement = Mock(), Mock()
    monkeypatch.setattr(bounded_processing, "_executor", broken)
    bounded_processing._reset_pool(broken)
    bounded_processing._executor = replacement
    bounded_processing._reset_pool(broken)
    assert bounded_processing._pool() is replacement
    broken.shutdown.assert_called_once()
    replacement.shutdown.assert_not_called()
