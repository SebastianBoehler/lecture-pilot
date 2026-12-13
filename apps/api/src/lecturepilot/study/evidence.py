"""Evidence state machine shared by concept and criterion tracks (spec §3).

untested -> needs_work -> supported -> independent_once -> demonstrated_after_delay, and
relearning after a later verified unaided failure. Only verified outcomes enter here.
"""

from __future__ import annotations

from datetime import timedelta

from lecturepilot.study.learner_state import (
    EvidenceObservation,
    EvidenceState,
    EvidenceTrack,
    StateTransition,
)

MIN_DELAY = timedelta(hours=24)
_INDEPENDENT = frozenset({"independent_once", "demonstrated_after_delay", "relearning"})


def demonstrated(passes: list[EvidenceObservation]) -> bool:
    """>=2 fresh unaided passes on distinct items, >=24 h apart, at least one applied."""
    for i, first in enumerate(passes):
        for second in passes[i + 1 :]:
            if first.item_id == second.item_id:
                continue
            if abs(second.ts - first.ts) < MIN_DELAY:
                continue
            if first.applied or second.applied:
                return True
    return False


def evaluate_track(key: str, observations: list[EvidenceObservation]) -> EvidenceTrack:
    state: EvidenceState = "untested"
    epoch_passes: list[EvidenceObservation] = []
    transitions: list[StateTransition] = []
    failures_since_pass = 0
    last_pass = last_failure = None
    ordered = sorted(observations, key=lambda o: (o.ts, o.attempt_id))
    for obs in ordered:
        before = state
        if obs.passed:
            last_pass = obs.ts
            failures_since_pass = 0
        else:
            last_failure = obs.ts
            failures_since_pass += 1
        if not obs.assisted and not obs.passed:
            # A verified unaided failure reopens any independent claim; history is kept.
            state = "relearning" if (state in _INDEPENDENT or epoch_passes) else "needs_work"
            epoch_passes = []
        elif not obs.assisted and obs.fresh:
            epoch_passes.append(obs)
            state = "demonstrated_after_delay" if demonstrated(epoch_passes) else "independent_once"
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
    )
