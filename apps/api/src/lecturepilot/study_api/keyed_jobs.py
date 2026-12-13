"""Bounded background tasks keyed by (course, subject): one live task per key."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field


@dataclass
class KeyedJobs:
    concurrency: int = 2
    tasks: dict[tuple[str, str], asyncio.Task] = field(default_factory=dict)
    _slots: asyncio.Semaphore | None = None

    def running(self, course_id: str, key: str) -> bool:
        task = self.tasks.get((course_id, key))
        return task is not None and not task.done()

    def start(self, course_id: str, key: str, work: Callable[[], Awaitable[None]]) -> None:
        if self.running(course_id, key):
            return
        self.tasks[(course_id, key)] = asyncio.create_task(self._bounded(work))

    async def _bounded(self, work: Callable[[], Awaitable[None]]) -> None:
        if self._slots is None:
            self._slots = asyncio.Semaphore(self.concurrency)
        async with self._slots:
            await work()

    async def wait(self) -> None:
        pending = [t for t in self.tasks.values() if not t.done()]
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
