"""Evidence state machine shared by concept, facet and criterion tracks (spec §3).

untested -> needs_work -> supported -> independent_once -> demonstrated_after_delay, and
relearning after a later verified unaided failure. Only verified outcomes enter here.

Mastery (`demonstrated_after_delay`) needs fresh unaided passes on distinct items on at least
two different later study days, each at least one sleep after the previous step: the first
after the learning moment (the track's first observation, or the unaided failure that
reopened it), the second after the first. One sleep = a later local calendar day AND at least
`MIN_SLEEP` (12 h, a heuristic) of elapsed time. Same-day passes never count toward mastery;
they reach `independent_once`, which stops same-day drilling. Where the track requires an
applied task, at least one of the two delayed passes is applied.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from lecturepilot.study.learner_state import (
    EvidenceObservation,
    EvidenceState,
    EvidenceTrack,
    StateTransition,
)

MIN_SLEEP = timedelta(hours=12)
_INDEPENDENT = frozenset({"independent_once", "demonstrated_after_delay", "relearning"})


def after_sleep(earlier: datetime, later: datetime, tz: ZoneInfo) -> bool:
    """`later` is on a later local day and at least `MIN_SLEEP` after `earlier`."""
    return (
        later.astimezone(tz).date() > earlier.astimezone(tz).date() and later - earlier >= MIN_SLEEP
    )


def delayed_passes(
    anchor: datetime, passes: list[EvidenceObservation], tz: ZoneInfo, require_applied: bool
) -> int:
    """0, 1 or 2: how many mastery steps the passes of one epoch complete."""
    first = [p for p in passes if after_sleep(anchor, p.ts, tz)]
    if not first:
        return 0
    for a in first:
        for b in passes:
            applied = a.applied or b.applied or not require_applied
            if b.item_id != a.item_id and applied and after_sleep(a.ts, b.ts, tz):
                return 2
    return 1


def evaluate_track(
    key: str,
    observations: list[EvidenceObservation],
    tz: ZoneInfo = ZoneInfo("UTC"),
    require_applied: bool = True,
) -> EvidenceTrack:
    state: EvidenceState = "untested"
    epoch_passes: list[EvidenceObservation] = []
    anchor: datetime | None = None
    steps = 0
    transitions: list[StateTransition] = []
    failures_since_pass = 0
    last_pass = last_failure = None
    ordered = sorted(observations, key=lambda o: (o.seq, o.ts))
    for obs in ordered:
        before = state
        anchor = anchor or obs.ts
        if obs.passed:
            last_pass = obs.ts
            failures_since_pass = 0
        else:
            last_failure = obs.ts
            failures_since_pass += 1
        if not obs.assisted and not obs.passed:
            # A verified unaided failure reopens any independent claim; history is kept and
            # the failure is the new learning moment.
            state = "relearning" if (state in _INDEPENDENT or epoch_passes) else "needs_work"
            epoch_passes, anchor, steps = [], obs.ts, 0
        elif not obs.assisted and obs.fresh:
            epoch_passes.append(obs)
            steps = delayed_passes(anchor, epoch_passes, tz, require_applied)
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
        learned_at=anchor,
        delayed_passes=steps,
    )
