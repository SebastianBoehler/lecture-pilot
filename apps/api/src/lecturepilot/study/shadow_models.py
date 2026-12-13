"""Shadow memory/ability models for the Diagnostics view (spec §3).

They are computed from replayed attempts and logged as prediction-vs-outcome pairs with log
loss. They never influence evidence states or planning until validated on the owner's data;
neither `replay` nor the planner imports this module.

- FSRS (py-fsrs, default parameters, fuzzing off) per item family. Ratings: unaided pass ->
  Good, assisted pass -> Hard, partial/failed/could-not-start -> Again. Default FSRS
  parameters are fitted on flashcard logs, which is exactly why this stays a shadow model.
- Elo per concept (theta) and item (b) over fresh, unaided, verified first attempts only.
  Initial b is 0: LLM difficulty labels do not predict empirical difficulty.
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


class ShadowPrediction(StrictRecord):
    model: Literal["fsrs", "elo"]
    attempt_id: str
    ts: datetime
    key: str
    p: float
    outcome: Literal[0, 1]


class ShadowReport(StrictRecord):
    as_of: datetime
    fsrs_retrievability: dict[str, float]
    elo_theta: dict[str, float]
    elo_b: dict[str, float]
    predictions: list[ShadowPrediction]
    log_loss: dict[str, float | None]


def shadow_models(state: LearnerState, now: datetime) -> ShadowReport:
    attempts = sorted(
        (a for a in state.committed() if a.verified and a.family_id),
        key=lambda a: (a.committed_at, a.attempt_id),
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


def _outcome(attempt: AttemptRecord) -> Literal[0, 1]:
    return 1 if attempt.full_credit and not attempt.assisted else 0


def _rating(attempt: AttemptRecord) -> Rating:
    if not attempt.full_credit:
        return Rating.Again
    return Rating.Hard if attempt.assisted else Rating.Good


def _utc(ts: datetime) -> datetime:
    return ts.astimezone(timezone.utc)


def _fsrs(
    attempts: list[AttemptRecord], now: datetime
) -> tuple[list[ShadowPrediction], dict[str, float]]:
    scheduler = Scheduler(enable_fuzzing=False)
    cards: dict[str, Card] = {}
    predictions: list[ShadowPrediction] = []
    for attempt in attempts:
        family = attempt.family_id or ""
        ts = _utc(attempt.committed_at)
        card = cards.get(family)
        if card is None:
            card = Card(card_id=zlib.crc32(family.encode("utf-8")), due=ts)
        elif card.last_review is not None:
            p = scheduler.get_card_retrievability(card, ts)
            predictions.append(
                ShadowPrediction(
                    model="fsrs",
                    attempt_id=attempt.attempt_id,
                    ts=attempt.committed_at,
                    key=family,
                    p=float(p),
                    outcome=_outcome(attempt),
                )
            )
        cards[family], _ = scheduler.review_card(card, _rating(attempt), review_datetime=ts)
    retrievability = {
        family: float(scheduler.get_card_retrievability(card, _utc(now)))
        for family, card in sorted(cards.items())
    }
    return predictions, retrievability


def _elo(
    attempts: list[AttemptRecord],
) -> tuple[list[ShadowPrediction], dict[str, float], dict[str, float]]:
    theta: dict[str, float] = {}
    b: dict[str, float] = {}
    predictions: list[ShadowPrediction] = []
    for attempt in attempts:
        if not attempt.fresh or attempt.assisted or not attempt.concept_ids:
            continue
        ability = sum(theta.get(c, 0.0) for c in attempt.concept_ids) / len(attempt.concept_ids)
        p = 1.0 / (1.0 + math.exp(-(ability - b.get(attempt.item_id, 0.0))))
        outcome = _outcome(attempt)
        predictions.append(
            ShadowPrediction(
                model="elo",
                attempt_id=attempt.attempt_id,
                ts=attempt.committed_at,
                key=attempt.item_id,
                p=p,
                outcome=outcome,
            )
        )
        delta = ELO_K * (outcome - p)
        for concept_id in attempt.concept_ids:
            theta[concept_id] = theta.get(concept_id, 0.0) + delta
        b[attempt.item_id] = b.get(attempt.item_id, 0.0) - delta
    return predictions, dict(sorted(theta.items())), dict(sorted(b.items()))


def _log_loss(predictions: list[ShadowPrediction]) -> float | None:
    if not predictions:
        return None
    total = 0.0
    for prediction in predictions:
        p = min(max(prediction.p, _EPS), 1 - _EPS)
        total -= math.log(p) if prediction.outcome else math.log(1 - p)
    return total / len(predictions)
