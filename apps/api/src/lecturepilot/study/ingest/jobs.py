"""Job context shared by pipeline steps: runners, status bookkeeping and bounded fan-out."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any, TypeVar

from lecturepilot.llm.model_client import ModelExecutionError
from lecturepilot.study.ingest.assemble import Harvest
from lecturepilot.study.ingest.calls import MissingArtifact, SealedLeak, StepRunner
from lecturepilot.study.ingest.extract import SourceChanged
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import FileCoverage, IngestStatus, PageManifest

UNIT_CONCURRENCY = 4
T = TypeVar("T")


def new_report() -> dict:
    return {
        "excluded_items": [],
        "hidden_gap_items": [],
        "gap_skipped": [],
        "rejected_anchors": [],
        "quarantined_edges": [],
        "generated_criteria": [],
        "grounded_criteria": [],
        "unpaired_solutions": [],
    }


@dataclass
class Job:
    paths: KnowledgePaths
    runner: StepRunner
    cache_only: StepRunner
    status: IngestStatus
    save: Callable[[], Awaitable[None]]
    offline: bool = False
    language: str = "en"
    course_title: str = ""
    glossary: dict[str, str] = field(default_factory=dict)  # abbreviation -> expansion
    sealed: StepRunner | None = None  # isolated sealed-paper calls; see sealed_extraction
    manifests: dict[str, PageManifest] = field(default_factory=dict)
    coverage: dict[str, list[FileCoverage]] = field(default_factory=dict)
    harvest: Harvest = field(default_factory=lambda: Harvest(materials=[], report=new_report()))

    def file_step(self, path: str | None, step: str, state: str) -> None:
        if path is not None and path in self.status.files:
            self.status.files[path].steps[step] = state


async def unit(job: Job, step: str, path: str | None, work: Callable[[], Awaitable[T]]) -> T | None:
    """Run one unit of a step; per-unit failures are recorded and the job continues."""
    meter = job.runner.step(step)
    job.file_step(path, step, "running")
    if meter.state == "pending":
        meter.state = "running"
        await job.save()  # show the step as soon as it starts, not after its first call
    try:
        result = await work()
    except MissingArtifact:
        job.file_step(path, step, "pending")
        return None
    except (ModelExecutionError, SourceChanged, SealedLeak, ValueError, OSError) as exc:
        # A refused (never sent) guarded call fails only this unit, not the whole course.
        message = f"{path or step}: {exc}"[:200]
        meter.errors = [*meter.errors[-19:], message]
        job.file_step(path, step, "failed")
        await job.save()
        return None
    job.file_step(path, step, "done")
    return result


def finish_steps(job: Job, *steps: str) -> None:
    for name in steps:
        meter = job.runner.step(name)
        meter.state = "failed" if meter.errors else "done"


def finish_all(job: Job) -> None:
    """At the end of a run, close every registered step, including `sealed-*` ones."""
    for meter in job.status.steps.values():
        if meter.state in ("pending", "running"):
            meter.state = "failed" if meter.errors else "done"


async def bounded(coroutines: list[Coroutine[Any, Any, T]]) -> list[T]:
    """Run coroutines with bounded concurrency; a fatal error cancels the rest."""
    gate = asyncio.Semaphore(UNIT_CONCURRENCY)

    async def gated(coroutine: Coroutine[Any, Any, T]) -> T:
        async with gate:
            return await coroutine

    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(gated(c)) for c in coroutines]
    except BaseExceptionGroup as failure:
        first: BaseException = failure
        while isinstance(first, BaseExceptionGroup):
            first = first.exceptions[0]
        raise first from None
    finally:
        # TaskGroup can cancel a wrapper while it is still waiting for the semaphore.
        for coroutine in coroutines:
            coroutine.close()
    return [task.result() for task in tasks]
