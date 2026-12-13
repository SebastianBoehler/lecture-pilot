"""Estimate costs with the installed price snapshot, never by contacting the provider."""

from contextvars import ContextVar
from datetime import datetime
from pathlib import Path

from fastapi import Request
from genai_prices import Usage, calc_price
from pydantic import AwareDatetime, BaseModel, Field, NonNegativeInt, model_validator

from lecturepilot.core.durable_files import exclusive_file_lock

current_course: ContextVar[str | None] = ContextVar("usage_course", default=None)


async def bind_usage_course(request: Request):
    token = current_course.set(request.path_params.get("course_id"))
    try:
        yield
    finally:
        current_course.reset(token)


def estimate_usd(row: dict) -> float | None:
    if row.get("input_tokens") is None or row.get("output_tokens") is None:
        return None
    provider, _, model = row["model"].partition("/")
    if provider == "gemini":
        provider = "google"
    usage = Usage(
        input_tokens=row["input_tokens"],
        output_tokens=row["output_tokens"],
        cache_read_tokens=row.get("cached_input_tokens", 0),
        cache_write_tokens=row.get("cache_write_input_tokens", 0),
        cache_write_1h_tokens=row.get("cache_write_1h_tokens", 0),
    )
    try:
        return float(calc_price(usage, model, provider_id=provider).total_price)
    except (LookupError, ValueError):
        return None


class UsageRow(BaseModel):
    time: AwareDatetime
    model: str
    course_id: str | None = None
    stage: str | None = None
    input_tokens: NonNegativeInt | None = None
    output_tokens: NonNegativeInt | None = None
    total_tokens: NonNegativeInt | None
    cached_input_tokens: NonNegativeInt = 0
    cache_write_input_tokens: NonNegativeInt = 0
    cache_write_1h_tokens: NonNegativeInt = 0
    estimated_cost_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def check_counts(self):
        if self.total_tokens is not None and (
            self.input_tokens is None or self.output_tokens is None
        ):
            raise ValueError("Incomplete token counts")
        return self


class Totals(BaseModel):
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cached_input_tokens: int = 0
    cache_write_input_tokens: int = 0
    estimated_cost_usd: float = 0
    unpriced_calls: int = 0
    unknown_token_calls: int = 0

    def add(self, row: dict) -> None:
        self.calls += 1
        if row.get("total_tokens") is None:
            self.unknown_token_calls += 1
        else:
            self.input_tokens += row["input_tokens"]
            self.output_tokens += row["output_tokens"]
            self.total_tokens += row["total_tokens"]
            self.cached_input_tokens += row.get("cached_input_tokens", 0)
            self.cache_write_input_tokens += row.get("cache_write_input_tokens", 0)
        if (cost := row.get("estimated_cost_usd")) is None:
            self.unpriced_calls += 1
        else:
            self.estimated_cost_usd = round(self.estimated_cost_usd + cost, 12)


class UsageReport(BaseModel):
    local_date: str
    today: Totals = Field(default_factory=Totals)
    total: Totals = Field(default_factory=Totals)
    by_course: dict[str, Totals] = Field(default_factory=dict)
    by_stage: dict[str, Totals] = Field(default_factory=dict)  # e.g. study.grade, ingest.*
    unreadable_rows: int = 0


def usage_report(path: Path) -> UsageReport:
    today = datetime.now().astimezone().date()
    report = UsageReport(local_date=today.isoformat())
    if not path.exists():
        return report
    with exclusive_file_lock(path), path.open("rb") as log:
        for line in log:
            try:
                entry = UsageRow.model_validate_json(line, strict=True)
                row = entry.model_dump(exclude_unset=True)
                day = entry.time.astimezone().date()
                if "estimated_cost_usd" not in row:
                    row["estimated_cost_usd"] = estimate_usd(row)
                report.total.add(row)
                if day == today:
                    report.today.add(row)
                if course := row.get("course_id"):
                    report.by_course.setdefault(course, Totals()).add(row)
                if stage := row.get("stage"):
                    report.by_stage.setdefault(stage, Totals()).add(row)
            except (ValueError, KeyError, TypeError):
                report.unreadable_rows += 1
    return report
