"""Progress (observed-only views) and the experimental shadow-model diagnostics.

Progress is `study/views.py`'s shape plus coverage fractions and a `self_graded` section:
self-marked successes that no grade verified schedule reviews but earn no mastery credit,
so they are counted apart rather than hidden.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from lecturepilot.study.shadow_models import ShadowPrediction, shadow_models
from lecturepilot.study.views import CalibrationRow, Coverage, ErrorLogEntry, OffloadingCounts
from lecturepilot.study.views import DelayedPerformance, delayed_performance, derive_views
from lecturepilot.study_api.concept_views import answered_item, concepts_view, self_marked_full
from lecturepilot.study_api.context import study_store
from lecturepilot.study_api.item_wire import Wire
from lecturepilot.study_api.knowledge_models import ConceptView
from lecturepilot.study_api.plan_entries import course_plan
from lecturepilot.study_api.store import StudyStore, now

router = APIRouter(prefix="/courses/{course_id}/study")
Store = Annotated[StudyStore, Depends(study_store)]


class CoverageView(Wire):
    detail: Coverage
    by_weight: float  # share of exam weight with any pass (0..1)
    independent_weight: float  # share with an independent pass
    demonstrated_weight: float  # share demonstrated after a delay
    touched_weight: float  # share attempted at least once


class SelfGraded(Wire):
    """Over self-marked attempts whose self-mark ticks every criterion and that no grade
    refuted: `passes == verified_passes + unverified_passes`."""

    passes: int
    verified_passes: int  # a verified grade confirms full credit
    unverified_passes: int  # no verified grade (self-mark only, pending, disputed, failed call)
    by_concept: dict[str, int]  # unverified passes per concept


class ProgressView(Wire):
    delayed: DelayedPerformance
    coverage: CoverageView
    calibration: list[CalibrationRow]
    offloading: OffloadingCounts
    error_log: list[ErrorLogEntry]
    self_graded: SelfGraded
    concepts: list[ConceptView]


class DiagnosticsView(Wire):
    experimental: bool = True
    as_of: datetime
    log_loss: dict[str, float | None]
    predictions: list[ShadowPrediction]
    fsrs_retrievability: dict[str, float]
    elo_theta: dict[str, float]
    elo_b: dict[str, float]


@router.get("/progress")
def progress(course_id: str, store: Store) -> ProgressView:
    snapshot = store.require_snapshot(course_id)
    state = store.state(course_id)
    views = derive_views(state, snapshot)
    total = views.coverage.total_weight or 0.0
    touched = sum(c.exam_weight for c in views.coverage.concepts if c.attempts)

    def share(weight: float) -> float:
        return weight / total if total else 0.0

    marked = [a for a in state.committed() if self_marked_full(a, answered_item(snapshot, a))]
    verified = [a for a in marked if a.verified and a.full_credit]
    unverified = [a for a in marked if not a.verified]
    paths = store.paths(course_id)
    lessons = {c.id for c in snapshot.concepts if paths.lesson(c.id).is_file()}
    concepts = concepts_view(snapshot, state, course_plan(store, course_id), lessons).concepts
    return ProgressView(
        delayed=delayed_performance(state),
        coverage=CoverageView(
            detail=views.coverage,
            by_weight=share(views.coverage.weight_with_any_pass),
            independent_weight=share(views.coverage.weight_with_independent_pass),
            demonstrated_weight=share(views.coverage.weight_demonstrated),
            touched_weight=share(touched),
        ),
        calibration=views.calibration,
        offloading=views.offloading,
        error_log=views.error_log,
        self_graded=SelfGraded(
            passes=len(verified) + len(unverified),
            verified_passes=len(verified),
            unverified_passes=len(unverified),
            by_concept=dict(Counter(c for a in unverified for c in a.concept_ids)),
        ),
        concepts=concepts,
    )


@router.get("/diagnostics")
def diagnostics(course_id: str, store: Store) -> DiagnosticsView:
    at = now()
    report = shadow_models(store.state(course_id, at), at)
    return DiagnosticsView(
        as_of=report.as_of,
        log_loss=report.log_loss,
        predictions=report.predictions,
        fsrs_retrievability=report.fsrs_retrievability,
        elo_theta=report.elo_theta,
        elo_b=report.elo_b,
    )
