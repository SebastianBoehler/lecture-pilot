"""Bound a complete model job, including validation retries."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from lecturepilot.llm.model_client import ModelExecutionError

MODEL_JOB_REQUEST_LIMIT = 60
MODEL_JOB_INPUT_TOKEN_LIMIT = 1_000_000
MODEL_JOB_OUTPUT_TOKEN_LIMIT = 120_000
MODEL_JOB_DEADLINE_SECONDS = 15 * 60


class ModelBudgetExceeded(ModelExecutionError):
    """A job exceeded its bounded request or token allowance."""


@dataclass
class ModelBudget:
    request_limit: int
    input_tokens_limit: int
    output_tokens_limit: int
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def reserve_request(self):
        self.check_tokens()
        if self.requests >= self.request_limit:
            raise ModelBudgetExceeded("Model job request budget exhausted.")
        self.requests += 1

    def record_tokens(self, usage):
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens
        self.check_tokens()

    def check_tokens(self):
        if (
            self.input_tokens >= self.input_tokens_limit
            or self.output_tokens >= self.output_tokens_limit
        ):
            raise ModelBudgetExceeded("Model job token budget exhausted.")


_current_budget: ContextVar[ModelBudget | None] = ContextVar("model_budget", default=None)


def current_model_budget():
    return _current_budget.get()


@contextmanager
def model_budget(
    *,
    request_limit=MODEL_JOB_REQUEST_LIMIT,
    input_tokens_limit=MODEL_JOB_INPUT_TOKEN_LIMIT,
    output_tokens_limit=MODEL_JOB_OUTPUT_TOKEN_LIMIT,
):
    # Nested jobs and concurrent critics consume the same request-local budget.
    if _current_budget.get() is not None:
        yield _current_budget.get()
        return
    budget = ModelBudget(request_limit, input_tokens_limit, output_tokens_limit)
    token = _current_budget.set(budget)
    try:
        yield budget
    finally:
        _current_budget.reset(token)
