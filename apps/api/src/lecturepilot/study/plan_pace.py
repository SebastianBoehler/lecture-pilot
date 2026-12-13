"""Pace: what the learner's own record says about their speed and retention (PACE.md).

Every rule here is a labelled heuristic, bounded and reported with its basis:

- Time factor: median of measured answer time / estimated time over the last 30 timed
  attempts (at least 5), clamped to [0.5, 2]. It scales item estimates.
- Gap multiplier per learner and concept, from delayed checks (unaided observations at least
  one sleep after an earlier pass of the same concept): +1 for a confident pass, -0.5 for a
  slow or low-confidence pass, -2 for a miss. Learner rate = 0.5 x mean over the last 20
  checks (at least 3); concept rate = 0.5 x mean over the concept's last 5 checks.
  Multiplier = clamp(2 ** (learner rate + concept rate), 0.5, 2).
- Learned time per course: median work minutes over the course's last 14 study days before
  today (at least 3 days); measured answer time plus the correction estimate.
- Finish pace: concepts first secured per study day (at least 3 study days).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from statistics import median
from zoneinfo import ZoneInfo

from lecturepilot.study.evidence import MIN_SLEEP, after_sleep
from lecturepilot.study.items import Item
from lecturepilot.study.learner_state import AttemptRecord, LearnerState
from lecturepilot.study.plan_models import CoursePlanInput

TIME_SAMPLES, MIN_TIME_SAMPLES = 30, 5
LEARNER_CHECKS, MIN_LEARNER_CHECKS, CONCEPT_CHECKS = 20, 3, 5
BUDGET_DAYS, MIN_BUDGET_DAYS = 14, 3
MIN_PACE_DAYS = 3
FACTOR_BOUNDS = (0.5, 2.0)
SLOW = 2.0  # a pass taking more than twice the estimate counts as slow
SECURE = frozenset({"independent_once", "demonstrated_after_delay"})


def clamp(value: float, bounds: tuple[float, float] = FACTOR_BOUNDS) -> float:
    return min(bounds[1], max(bounds[0], value))


def next_sleep(ts: datetime, tz: ZoneInfo) -> datetime:
    """The first moment one sleep after `ts`: next local day and at least `MIN_SLEEP`."""
    midnight = datetime.combine(ts.astimezone(tz).date() + timedelta(days=1), time(), tz)
    return max(ts + MIN_SLEEP, midnight)


def correction_minutes(est: int) -> int:
    """Time to compare with the reference and repair the first faulty step."""
    return max(2, math.ceil(0.5 * est))


def work_minutes(record: AttemptRecord, item: Item | None) -> int:
    """Minutes one committed attempt took: measured answer time (capped at 3x the estimate)
    plus the correction estimate; the estimate alone when nothing was measured."""
    if item is None:
        return 0
    if record.elapsed_s:
        answered = min(math.ceil(record.elapsed_s / 60), 3 * item.est_minutes)
        return answered + correction_minutes(item.est_minutes)
    return item.est_minutes + correction_minutes(item.est_minutes)


@dataclass(frozen=True)
class Pace:
    time_factor: float = 1.0
    time_samples: int = 0
    learner_rate: float = 0.0
    learner_checks: int = 0
    concept_rates: dict[tuple[str, str], float] = field(default_factory=dict)

    def multiplier(self, course_id: str, concept_id: str) -> float:
        rate = self.learner_rate + self.concept_rates.get((course_id, concept_id), 0.0)
        return round(clamp(2**rate), 3)


def _committed(inputs: Sequence[CoursePlanInput]):
    for data in inputs:
        for record in data.state.committed():
            item = data.knowledge.item_revision(record.item_id, record.item_revision)
            yield data, record, item


def _time_factor(inputs: Sequence[CoursePlanInput]) -> tuple[float, int]:
    timed = sorted(
        (record.committed_at, record.elapsed_s / (60 * item.est_minutes))
        for _, record, item in _committed(inputs)
        if item is not None and item.est_minutes and record.elapsed_s and not record.assisted
    )[-TIME_SAMPLES:]
    if len(timed) < MIN_TIME_SAMPLES:
        return 1.0, len(timed)
    return round(clamp(median(r for _, r in timed)), 3), len(timed)


def _score(record: AttemptRecord | None, item: Item | None, passed: bool) -> float:
    if not passed:
        return -2.0
    slow = bool(record and item and record.elapsed_s) and (
        record.elapsed_s > SLOW * 60 * item.est_minutes
    )
    low = record is not None and record.confidence is not None and record.confidence <= 2
    return -0.5 if slow or low else 1.0


def delayed_checks(data: CoursePlanInput, tz: ZoneInfo) -> list[tuple[datetime, str, float]]:
    """(time, concept id, score) of every unaided observation one sleep after an earlier pass
    of the same concept."""
    records = {a.attempt_id: a for a in data.state.attempts}
    out = []
    for concept_id, track in data.state.concepts.items():
        last_pass = None
        for obs in track.history:
            if (
                not obs.assisted
                and last_pass
                and after_sleep(last_pass.ts, obs.ts, tz, last_pass.day, obs.day)
            ):
                record = records.get(obs.attempt_id)
                item = data.knowledge.item_revision(obs.item_id, obs.item_revision)
                out.append((obs.ts, concept_id, _score(record, item, obs.passed)))
            if obs.passed:
                last_pass = obs
    return out


def pace(inputs: Sequence[CoursePlanInput], tz: ZoneInfo) -> Pace:
    factor, samples = _time_factor(inputs)
    checks = sorted(
        (ts, data.course.id, concept_id, score)
        for data in inputs
        for ts, concept_id, score in delayed_checks(data, tz)
    )
    recent = [score for *_, score in checks[-LEARNER_CHECKS:]]
    learner = 0.5 * sum(recent) / len(recent) if len(recent) >= MIN_LEARNER_CHECKS else 0.0
    by_concept: dict[tuple[str, str], list[float]] = {}
    for _, course_id, concept_id, score in checks:
        by_concept.setdefault((course_id, concept_id), []).append(score)
    rates = {
        key: 0.5 * sum(s[-CONCEPT_CHECKS:]) / len(s[-CONCEPT_CHECKS:])
        for key, s in by_concept.items()
    }
    return Pace(factor, samples, round(learner, 3), len(checks), rates)


def learned_minutes(data: CoursePlanInput, tz: ZoneInfo, today: date) -> int | None:
    """Median measured work minutes per study day of one course over its last
    `BUDGET_DAYS` study days before today, once there are `MIN_BUDGET_DAYS` of them."""
    per_day: dict[date, int] = {}
    for _, record, item in _committed([data]):
        day = record.committed_at.astimezone(tz).date()
        if day < today:
            per_day[day] = per_day.get(day, 0) + work_minutes(record, item)
    days = sorted(per_day)[-BUDGET_DAYS:]
    if len(days) < MIN_BUDGET_DAYS:
        return None
    return math.ceil(median(per_day[d] for d in days))


def finish_pace(state: LearnerState, tz: ZoneInfo) -> float | None:
    """Concepts first secured per study day, once there are enough study days."""
    days = {a.committed_at.astimezone(tz).date() for a in state.committed()}
    secured = sum(
        1 for t in state.concepts.values() if any(s.state in SECURE for s in t.transitions)
    )
    if len(days) < MIN_PACE_DAYS or not secured:
        return None
    return secured / len(days)
