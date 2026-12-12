"""Bound concurrent background generation jobs in one API process."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

BACKGROUND_GENERATION_SLOTS = 2


@asynccontextmanager
async def background_generation_slot(app: Any) -> AsyncIterator[None]:
    slots = getattr(app.state, "background_generation_slots", None)
    if slots is None:
        slots = app.state.background_generation_slots = asyncio.Semaphore(
            BACKGROUND_GENERATION_SLOTS
        )
    async with slots:
        yield
