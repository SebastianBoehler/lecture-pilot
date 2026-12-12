import asyncio
from types import SimpleNamespace
from lecturepilot.llm.generation_slots import (
    BACKGROUND_GENERATION_SLOTS,
    background_generation_slot,
)


async def test_generation_concurrency_is_bounded():
    app = SimpleNamespace(state=SimpleNamespace())
    active = peak = 0

    async def generate():
        nonlocal active, peak
        async with background_generation_slot(app):
            active += 1
            peak = max(active, peak)
            await asyncio.sleep(0)
            active -= 1

    await asyncio.gather(*(generate() for _ in range(10)))
    assert peak == BACKGROUND_GENERATION_SLOTS
