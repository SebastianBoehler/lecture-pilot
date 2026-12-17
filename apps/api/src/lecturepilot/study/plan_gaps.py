"""Success gaps by phase (PACE.md). All gaps are labelled heuristics; due dates are latest-by.

- Mastery phase (a checked concept is not yet demonstrated after a delay): check 1 is due on
  the next study day after the learning moment; check 2 one day after check 1, or two when the
  gap multiplier is at least 1.5. A check counts only from one sleep after the previous step
  (`earliest_at`), so a fast learner reaches demonstrated mastery on day 2 after learning.
- Maintenance phase (every checked concept demonstrated): max(1, round(0.2 x horizon x
  multiplier)) days, the horizon being the study days left to the exam, else finishing the
  remaining concepts at the observed pace plus a retention horizon. A maintenance check may be
  pulled forward once half its gap has passed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from lecturepilot.study.evidence import MASTERY_INTERVAL
from lecturepilot.study.plan_calendar import round_half_up
from lecturepilot.study.plan_context import CourseContext
from lecturepilot.study.plan_pace import next_sleep

MAINTENANCE_RATIO = 0.2
LONG_SECOND_STEP = 1.5  # multiplier from which mastery check 2 waits two days


@dataclass(frozen=True)
class Success:
    gap: int
    due_on: date  # latest-by date
    phase: str
    step: int | None
    earliest_at: datetime | None
    multiplier: float
    text: str


def success(ctx: CourseContext, concept_ids: list[str], day: date) -> Success:
    multiplier = ctx.multiplier(concept_ids)
    tracks = [t for c in concept_ids if (t := ctx.state.concepts.get(c)) is not None]
    learning = [t for t in tracks if t.state != "demonstrated_after_delay"]
    if learning:
        step = min(t.delayed_passes for t in learning) + 1
        gap = 2 if step == 2 and multiplier >= LONG_SECOND_STEP else 1
        steps = [t.step_at for t in learning if t.step_at]
        earliest = max(
            (
                max(next_sleep(t.step_at, ctx.cal.tz), t.step_at + MASTERY_INTERVAL)
                if t.delayed_passes
                else next_sleep(t.step_at, ctx.cal.tz)
                for t in learning
                if t.step_at
            ),
            default=None,
        )
        start = max(ctx.cal.local_date(m) for m in steps) if steps else day
        opens = f"; counts from {_local(ctx, earliest)}" if earliest else ""
        return Success(
            gap,
            start + timedelta(days=gap),  # counted from the concept's last mastery step
            "mastery",
            step,
            earliest,
            multiplier,
            f"mastery check {step} of 2 after one sleep, due within {gap} day(s){opens} "
            f"(gap multiplier {multiplier:g}, heuristic)",
        )
    left = ctx.cal.days_remaining_on(day)
    basis = "study days left"
    if left is None:
        left, basis = ctx.horizon_days(), "day horizon at your pace"
    gap = max(1, round_half_up(MAINTENANCE_RATIO * left * multiplier))
    opens = day + timedelta(days=max(1, math.ceil(gap / 2)))
    return Success(
        gap,
        day + timedelta(days=gap),
        "maintenance",
        None,
        datetime.combine(opens, time(), ctx.cal.tz),
        multiplier,
        f"maintenance check after max(1, round(0.2 x {left} {basis} x {multiplier:g})) = "
        f"{gap} day(s) (spacing heuristic)",
    )


def _local(ctx: CourseContext, moment: datetime) -> str:
    return moment.astimezone(ctx.cal.tz).strftime("%Y-%m-%d %H:%M")
