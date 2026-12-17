"""Build `SetView`, `MockSummary` and the results summary of a mock or worksheet.

Model verdicts enter the agreement table only after the learner's self-grade, so the
self-grade stays independent of the model's opinion.
"""

from __future__ import annotations

from lecturepilot.study_api.answers import StoredAnswer
from lecturepilot.study_api.attempt_models import AnswerView
from lecturepilot.study_api.attempt_views import CourseData, answer_view, attempt_view, load
from lecturepilot.study_api.attempt_views import machine_grade
from lecturepilot.study_api.attempt_meta import read_meta
from lecturepilot.study_api.item_wire import attempt_item_view
from lecturepilot.study_api.mock_store import MockRecord
from lecturepilot.study_api.set_models import (
    AgreementRow,
    ConceptResult,
    MockSummary,
    SetSummary,
    SetView,
)
from lecturepilot.study_api.store import StudyStore, now
from lecturepilot.study_api.worksheet_store import WorksheetRecord


def mock_images_url(course_id: str, mock_id: str) -> str:
    return f"/courses/{course_id}/study/mocks/{mock_id}/images/"


def worksheet_images_url(worksheet_id: str) -> str:
    return f"/study/worksheets/{worksheet_id}/images/"


def mock_summary(record: MockRecord) -> MockSummary:
    return MockSummary(
        mock_id=record.mock_id,
        course_id=record.course_id,
        kind=record.kind,
        delivery=record.delivery,
        timed=record.timed,
        minutes=record.minutes,
        created_at=record.created_at,
        started_at=record.started_at,
        ends_at=record.ends_at,
        now=now(),
        state=record.state,
        gating=record.gating(),
        exam_conditions_until=record.exam_conditions_until(),
        submitted_at=record.submitted_at,
        finished_at=record.finished_at,
        items=len(record.item_ids),
    )


def draft_view(base: str, draft: StoredAnswer) -> AnswerView:
    """An autosaved draft; `base` is the set's image URL prefix (ending in `/images/`)."""
    return AnswerView(
        markdown=draft.markdown,
        images=[base + name for name in draft.images],
        choice=draft.choice,
        numeric=draft.numeric,
        ordering=draft.ordering,
        could_not_start=draft.could_not_start,
    )


def summary(data: CourseData, item_ids: list[str], attempts: dict[str, str]) -> SetSummary:
    titles = {c.id: c.title for c in data.snapshot.concepts}
    concepts: dict[str, ConceptResult] = {}
    rows: list[AgreementRow] = []
    totals = {"score": 0.0, "max": 0.0, "verified": 0.0, "self": 0.0, "graded": 0}
    unresolved: list[str] = []
    for item_id in item_ids:
        record = data.record(attempts[item_id])
        item = data.item_of(record)
        points = {c.id: c.points for c in item.private.criteria}
        top = float(sum(points.values()))
        mine = record.self_marked
        grade = machine_grade(data, record.attempt_id) if mine is not None else None
        model = sorted(v.id for v in grade.criteria_verdicts if v.met) if grade else None
        score = 0.0
        awarded = set()
        self_only = mine is not None and record.unverified_reason == "self-marked only"
        if record.verified:
            awarded = set(record.criteria_met)
            score = float(sum(points.get(c, 0.0) for c in record.criteria_met))
            totals["verified"] += score
        elif self_only:
            awarded = set(mine)
            score = float(sum(points.get(c, 0.0) for c in mine))
            totals["self"] += score
        graded = record.verified or self_only or record.could_not_start
        totals["graded"] += int(graded)
        if not graded:
            unresolved.append(item_id)
        totals["score"] += score
        totals["max"] += top
        for concept_id in item.concept_ids:
            tested = [c for c in item.private.criteria if concept_id in item.criterion_concepts(c)]
            if not tested:
                continue
            row = concepts.setdefault(
                concept_id,
                ConceptResult(
                    concept_id=concept_id,
                    title=titles.get(concept_id, concept_id),
                    score=0.0,
                    max_score=0.0,
                    items=0,
                    named_errors=[],
                ),
            )
            row.score += sum(c.points for c in tested if c.id in awarded)
            row.max_score += sum(c.points for c in tested)
            row.items += 1
            missed = any(c.id not in awarded for c in tested)
            if missed and record.named_error and record.named_error not in row.named_errors:
                row.named_errors.append(record.named_error)
        rows.append(
            AgreementRow(
                item_id=item_id,
                attempt_id=record.attempt_id,
                self_criteria=sorted(mine) if mine is not None else None,
                model_criteria=model,
                agree=None if mine is None or model is None else sorted(mine) == model,
                verified=record.verified,
            )
        )
    return SetSummary(
        items=len(item_ids),
        graded_items=totals["graded"],
        score=totals["score"],
        max_score=totals["max"],
        verified_score=totals["verified"],
        self_graded_score=totals["self"],
        unresolved_items=len(unresolved),
        unresolved_item_ids=unresolved,
        by_concept=sorted(concepts.values(), key=lambda c: (-c.max_score, c.title)),
        agreement=rows,
    )


def _set_view(store: StudyStore, record, base: dict, closed: bool) -> SetView:
    data = load(store, record.course_id)
    items, answers = [], {}
    for item_id in record.item_ids:
        attempt = data.record(record.attempts[item_id])
        item = data.item_of(attempt)
        items.append(
            attempt_item_view(
                item,
                attempt.attempt_id,
                attempt.mode or "mock",
                attempt.variant,
                data.materials,
                show_sources=closed and attempt.revealed,
            )
        )
        if closed:
            meta = read_meta(data.paths, attempt.attempt_id)
            if (answer := answer_view(data, attempt.attempt_id, meta)) is not None:
                answers[item_id] = answer
    results = summary_ = None
    if closed:
        results = [attempt_view(data, record.attempts[i]) for i in record.item_ids]
        summary_ = summary(data, record.item_ids, record.attempts)
    return SetView(
        **base,
        course_id=record.course_id,
        now=now(),
        solutions_opened_before=record.solutions_opened_before,
        items=items,
        attempts=dict(record.attempts),
        answers=answers,
        results=results,
        summary=summary_,
    )


def mock_view(store: StudyStore, record: MockRecord) -> SetView:
    view = _set_view(
        store,
        record,
        {
            "kind": record.kind,
            "mock_id": record.mock_id,
            "delivery": record.delivery,
            "timed": record.timed,
            "minutes": record.minutes,
            "created_at": record.created_at,
            "started_at": record.started_at,
            "ends_at": record.ends_at,
            "state": record.state,
            "gating": record.gating(),
            "exam_conditions_until": record.exam_conditions_until(),
            "finished_at": record.finished_at,
            "submitted_at": record.submitted_at,
            "selection_note": record.selection_note,
        },
        record.closed,
    )
    if not record.closed:
        view.answers = {
            item_id: draft_view(mock_images_url(record.course_id, record.mock_id), draft)
            for item_id, draft in record.drafts.items()
        }
    return view


def worksheet_view(store: StudyStore, record: WorksheetRecord) -> SetView:
    browser = record.delivery == "browser"
    view = _set_view(
        store,
        record,
        {
            "kind": "worksheet",
            "worksheet_id": record.worksheet_id,
            "delivery": record.delivery,
            "timed": False,
            "minutes": None,
            "created_at": record.created_at,
            "started_at": record.created_at,
            "ends_at": None,
            "state": "finished" if record.closed else "open",
            "gating": False,
            "exam_conditions_until": None,
            "finished_at": record.finished_at,
            "submitted_at": record.finished_at if browser else None,
            "worked_example_ids": list(record.worked_example_ids),
        },
        record.closed,
    )
    if browser and not record.closed:
        view.answers = {
            item_id: draft_view(worksheet_images_url(record.worksheet_id), draft)
            for item_id, draft in record.drafts.items()
        }
    return view
