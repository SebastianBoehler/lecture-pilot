"""Shadow memory/ability models for the Diagnostics view (spec §3).

They are computed from replayed attempts and logged as prediction-vs-outcome pairs with log
loss. They never influence evidence states or planning until validated on the owner's data;
neither `replay` nor the planner imports this module.

Predictions are prefix-honest: each probability uses only verdicts known (per the attempt's
verdict timeline) before that attempt was committed; delayed grades and adjudications act on
later predictions only. The eventual label is joined separately. The target is an unaided
full-credit answer; assisted attempts are labelled 0 and flagged `assisted`.

- FSRS (py-fsrs, default parameters, fuzzing off) per item family. Ratings: unaided pass ->
  Good, assisted pass -> Hard, partial/failed/could-not-start -> Again. Default FSRS
  parameters are fitted on flashcard logs, which is exactly why this stays a shadow model.
- Elo per concept (theta) and item (b) over fresh, unaided first attempts. An update applies
  when the verdict becomes known and is reversed if it is later disputed. Initial b is 0: LLM
  difficulty labels do not predict empirical difficulty. Fresh-only means an item's b is never
  reused for a prediction, so b is descriptive only.
"""

from __future__ import annotations

import math
import zlib
from datetime import datetime, timezone
from typing import Literal

from fsrs import Card, Rating, Scheduler

from lecturepilot.study.learner_state import AttemptRecord, LearnerState
from lecturepilot.study.records import StrictRecord

ELO_K = 0.4
_EPS = 1e-4
VERIFIED = frozenset({"passed", "partial", "failed"})


class ShadowPrediction(StrictRecord):
    model: Literal["fsrs", "elo"]
    attempt_id: str
    ts: datetime
    key: str
    p: float
    outcome: Literal[0, 1]
    assisted: bool = False


class ShadowReport(StrictRecord):
    as_of: datetime
    fsrs_retrievability: dict[str, float]
    elo_theta: dict[str, float]
    elo_b: dict[str, float]
    predictions: list[ShadowPrediction]
    log_loss: dict[str, float | None]


def shadow_models(state: LearnerState, now: datetime) -> ShadowReport:
    attempts = sorted(
        (a for a in state.committed() if a.family_id and a.commit_seq is not None),
        key=lambda a: a.commit_seq or 0,
    )
    fsrs_predictions, retrievability = _fsrs(attempts, now)
    elo_predictions, theta, b = _elo(attempts)
    predictions = sorted(
        [*fsrs_predictions, *elo_predictions], key=lambda p: (p.ts, p.attempt_id, p.model)
    )
    return ShadowReport(
        as_of=now,
        fsrs_retrievability=retrievability,
        elo_theta=theta,
        elo_b=b,
        predictions=predictions,
        log_loss={"fsrs": _log_loss(fsrs_predictions), "elo": _log_loss(elo_predictions)},
    )


def _known_outcome(attempt: AttemptRecord, seq: int | None) -> str:
    """The attempt's outcome as known strictly before replay position `seq` (None: final)."""
    known = "open"
    for change in attempt.verdict_timeline:
        if seq is not None and change.seq >= seq:
            break
        known = change.outcome
    return known


def _label(outcome: str, assisted: bool) -> Literal[0, 1]:
    return 1 if outcome == "passed" and not assisted else 0


def _rating(outcome: str, assisted: bool) -> Rating:
    if outcome != "passed":
        return Rating.Again
    return Rating.Hard if assisted else Rating.Good


def _utc(ts: datetime) -> datetime:
    return ts.astimezone(timezone.utc)


def _card(
    scheduler: Scheduler, family: str, history: list[AttemptRecord], seq: int | None
) -> Card | None:
    """The family's card from the reviews whose verdicts were verified before `seq`."""
    card: Card | None = None
    for prior in history:
        outcome = _known_outcome(prior, seq)
        if outcome not in VERIFIED:
            continue
        ts = _utc(prior.committed_at)
        if card is None:
            card = Card(card_id=zlib.crc32(family.encode("utf-8")), due=ts)
        card, _ = scheduler.review_card(card, _rating(outcome, prior.assisted), review_datetime=ts)
    return card


def _fsrs(
    attempts: list[AttemptRecord], now: datetime
) -> tuple[list[ShadowPrediction], dict[str, float]]:
    scheduler = Scheduler(enable_fuzzing=False)
    by_family: dict[str, list[AttemptRecord]] = {}
    predictions: list[ShadowPrediction] = []
    for attempt in attempts:
        family = attempt.family_id or ""
        history = by_family.setdefault(family, [])
        final = _known_outcome(attempt, None)
        card = _card(scheduler, family, history, attempt.commit_seq)
        if final in VERIFIED and card is not None:
            p = scheduler.get_card_retrievability(card, _utc(attempt.committed_at))
            predictions.append(
                ShadowPrediction(
                    model="fsrs",
                    attempt_id=attempt.attempt_id,
                    ts=attempt.committed_at,
                    key=family,
                    p=float(p),
                    outcome=_label(final, attempt.assisted),
                    assisted=attempt.assisted,
                )
            )
        history.append(attempt)
    retrievability = {}
    for family, history in sorted(by_family.items()):
        card = _card(scheduler, family, history, None)
        if card is not None:
            retrievability[family] = float(scheduler.get_card_retrievability(card, _utc(now)))
    return predictions, retrievability


def _elo(
    attempts: list[AttemptRecord],
) -> tuple[list[ShadowPrediction], dict[str, float], dict[str, float]]:
    """Process commits (predict) and verdict changes (update) in replay order."""
    eligible = [a for a in attempts if a.fresh and not a.assisted and a.concept_ids]
    steps = sorted(
        [(a.commit_seq or 0, 0, a, None) for a in eligible]
        + [(c.seq, 1, a, c.outcome) for a in eligible for c in a.verdict_timeline],
        key=lambda step: (step[0], step[1], step[2].attempt_id),
    )
    theta: dict[str, float] = {}
    b: dict[str, float] = {}
    p_at: dict[str, float] = {}
    applied: dict[str, float] = {}
    for _, kind, attempt, outcome in steps:
        if kind == 0:
            ability = sum(theta.get(c, 0.0) for c in attempt.concept_ids) / len(attempt.concept_ids)
            p_at[attempt.attempt_id] = 1.0 / (
                1.0 + math.exp(-(ability - b.get(attempt.item_id, 0.0)))
            )
            continue
        p = p_at[attempt.attempt_id]
        target = ELO_K * (_label(outcome, False) - p) if outcome in VERIFIED else 0.0
        delta = target - applied.get(attempt.attempt_id, 0.0)
        applied[attempt.attempt_id] = target
        for concept_id in attempt.concept_ids:
            theta[concept_id] = theta.get(concept_id, 0.0) + delta
        b[attempt.item_id] = b.get(attempt.item_id, 0.0) - delta
    predictions = [
        ShadowPrediction(
            model="elo",
            attempt_id=a.attempt_id,
            ts=a.committed_at,
            key=a.item_id,
            p=p_at[a.attempt_id],
            outcome=_label(_known_outcome(a, None), False),
        )
        for a in eligible
        if _known_outcome(a, None) in VERIFIED
    ]
    ever = [a for a in eligible if any(c.outcome in VERIFIED for c in a.verdict_timeline)]
    items = {a.item_id for a in ever}
    concepts = {c for a in ever for c in a.concept_ids}
    return (
        predictions,
        {c: value for c, value in sorted(theta.items()) if c in concepts},
        {item_id: value for item_id, value in sorted(b.items()) if item_id in items},
    )


def _log_loss(predictions: list[ShadowPrediction]) -> float | None:
    if not predictions:
        return None
    total = 0.0
    for prediction in predictions:
        p = min(max(prediction.p, _EPS), 1 - _EPS)
        total -= math.log(p) if prediction.outcome else math.log(1 - p)
    return total / len(predictions)
