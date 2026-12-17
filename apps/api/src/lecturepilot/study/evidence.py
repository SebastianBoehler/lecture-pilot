"""Evidence state machine shared by concept, facet and criterion tracks (spec §3).

untested -> needs_work -> supported -> independent_once -> demonstrated_after_delay, and
relearning after a later verified unaided failure. Only verified outcomes enter here.

Mastery (`demonstrated_after_delay`) needs fresh unaided passes on distinct items on at least
two different later study days, each at least one sleep after the previous step: the first
after the learning moment (the track's first observation, or the unaided failure that
reopened it), the second after the first. One sleep = a later local calendar day AND at least
`MIN_SLEEP` (12 h, a heuristic) of elapsed time. The two qualifying passes must be at least 24 hours apart.
Same-day passes never count toward mastery;
they reach `independent_once`, which stops same-day drilling. Where the track requires an
applied task, at least one of the two delayed passes is applied. The local day of an
observation is the study day recorded at commit (`EvidenceObservation.day`); only legacy
observations without one are dated in the replay zone.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from lecturepilot.study.learner_state import (
    EvidenceObservation,
    EvidenceState,
    EvidenceTrack,
    StateTransition,
)

MIN_SLEEP = timedelta(hours=12)
MASTERY_INTERVAL = timedelta(hours=24)
_INDEPENDENT = frozenset({"independent_once", "demonstrated_after_delay", "relearning"})


Moment = tuple[datetime, date | None]  # (time, recorded study day or None)


def study_day(ts: datetime, day: date | None, tz: ZoneInfo) -> date:
    return day if day is not None else ts.astimezone(tz).date()


def after_sleep(
    earlier: datetime,
    later: datetime,
    tz: ZoneInfo,
    earlier_day: date | None = None,
    later_day: date | None = None,
) -> bool:
    """`later` is on a later study day and at least `MIN_SLEEP` after `earlier`."""
    later_than = study_day(later, later_day, tz) > study_day(earlier, earlier_day, tz)
    return later_than and later - earlier >= MIN_SLEEP


def mastery_steps(
    anchor: Moment, passes: list[EvidenceObservation], tz: ZoneInfo, require_applied: bool
) -> tuple[int, datetime]:
    """(0, 1 or 2 mastery steps the passes of one epoch complete, the moment of the last
    completed step): the next step counts one sleep after that moment (the anchor at 0)."""
    first = [p for p in passes if after_sleep(anchor[0], p.ts, tz, anchor[1], p.day)]
    if not first:
        return 0, anchor[0]
    for b in passes:
        for a in first:
            applied = a.applied or b.applied or not require_applied
            if (
                b.item_id != a.item_id
                and applied
                and b.ts - a.ts >= MASTERY_INTERVAL
                and after_sleep(a.ts, b.ts, tz, a.day, b.day)
            ):
                return 2, b.ts
    return 1, first[0].ts


def evaluate_track(
    key: str,
    observations: list[EvidenceObservation],
    tz: ZoneInfo = ZoneInfo("UTC"),
    require_applied: bool = True,
) -> EvidenceTrack:
    state: EvidenceState = "untested"
    epoch_passes: list[EvidenceObservation] = []
    anchor: Moment | None = None
    steps, step_at = 0, None
    transitions: list[StateTransition] = []
    failures_since_pass = 0
    last_pass = last_failure = None
    ordered = sorted(observations, key=lambda o: (o.seq, o.ts))
    for obs in ordered:
        before = state
        anchor = anchor or (obs.ts, obs.day)
        if obs.passed:
            last_pass = obs.ts
            failures_since_pass = 0
        elif not obs.assisted:
            last_failure = obs.ts
            failures_since_pass += 1
        if not obs.assisted and not obs.passed:
            # A verified unaided failure reopens any independent claim; history is kept and
            # the failure is the new learning moment.
            state = "relearning" if (state in _INDEPENDENT or epoch_passes) else "needs_work"
            epoch_passes, anchor, steps, step_at = [], (obs.ts, obs.day), 0, obs.ts
        elif not obs.assisted and obs.fresh:
            epoch_passes.append(obs)
            steps, step_at = mastery_steps(anchor, epoch_passes, tz, require_applied)
            state = "demonstrated_after_delay" if steps >= 2 else "independent_once"
        elif obs.passed:
            # Help or a repeated item: success without independent credit.
            if state in ("untested", "needs_work"):
                state = "supported"
        elif state in ("untested", "supported"):
            state = "needs_work"
        if state != before:
            transitions.append(StateTransition(ts=obs.ts, attempt_id=obs.attempt_id, state=state))
    return EvidenceTrack(
        key=key,
        state=state,
        history=ordered,
        transitions=transitions,
        failures_since_pass=failures_since_pass,
        last_pass_at=last_pass,
        last_failure_at=last_failure,
        learned_at=anchor[0] if anchor else None,
        delayed_passes=steps,
        step_at=step_at or (anchor[0] if anchor else None),
    )
