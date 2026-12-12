"""Bound complete planning workflows, including their repairs and reviewers."""

import asyncio
from functools import wraps

from lecturepilot.llm.model_budget import (
    model_budget,
    ModelBudgetExceeded,
    MODEL_JOB_DEADLINE_SECONDS,
)


def bounded_model_job(function):
    @wraps(function)
    async def run(*args, **kwargs):
        with model_budget():
            try:
                async with asyncio.timeout(MODEL_JOB_DEADLINE_SECONDS):
                    return await function(*args, **kwargs)
            except TimeoutError as exc:
                raise ModelBudgetExceeded("Model planning job deadline reached.") from exc

    return run
