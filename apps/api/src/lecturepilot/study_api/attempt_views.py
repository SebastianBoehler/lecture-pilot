"""Build `AttemptView` and `GradeView` from the replayed state, the log and side files.

Stages: issued → committed → rated → revealed (self-mark outstanding) → graded (self-mark
done, machine grade still pending or failed) → correcting (a correction is expected) → done. The grade's verdicts, score and named error
are withheld until the learner saved or skipped the self-mark, so the self-mark stays an
independent calibration signal.
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException

from lecturepilot.study.events import Graded, StudyEvent
from lecturepilot.study.ingest.records import MaterialsFile
from lecturepilot.study.items import Item
from lecturepilot.study.knowledge import KnowledgeSnapshot
from lecturepilot.study.learner_state import AttemptRecord, LearnerState
from lecturepilot.study_api.answers import StoredAnswer
from lecturepilot.study_api.attempt_meta import AttemptMeta, read_meta
from lecturepilot.study_api.attempt_models import (
    AnswerView,
    AttemptView,
    CorrectionView,
    CriterionView,
    GradeView,
    HelpView,
    RevealView,
    VerdictView,
)
from lecturepilot.study_api.item_wire import attempt_item_view, canonical_steps, has_steps
from lecturepilot.study_api.paths import StudyPaths
from lecturepilot.study_api.store import StudyStore, now, read_json


@dataclass
class CourseData:
    store: StudyStore
    course_id: str
    paths: StudyPaths
    snapshot: KnowledgeSnapshot
    materials: MaterialsFile
    events: list[StudyEvent]
    state: LearnerState

    def record(self, attempt_id: str) -> AttemptRecord:
        try:
            return self.state.attempt(attempt_id)
        except KeyError as error:
            raise HTTPException(404, "Attempt not found.") from error

    def item_of(self, record: AttemptRecord) -> Item:
        item = self.snapshot.item_revision(record.item_id, record.item_revision)
        if item is None:
            raise HTTPException(409, "The item of this attempt no longer exists.")
        return item


def load(store: StudyStore, course_id: str) -> CourseData:
    snapshot = store.require_snapshot(course_id)
    events = store.events(course_id)
    from lecturepilot.study.replay import replay

    return CourseData(
        store=store,
        course_id=course_id,
        paths=store.paths(course_id),
        snapshot=snapshot,
        materials=store.materials(course_id),
        events=events,
        state=replay(events, snapshot, now()),
    )


def machine_grade(data: CourseData, attempt_id: str) -> Graded | None:
    grades = [
        e
        for e in data.events
        if isinstance(e, Graded) and e.attempt_id == attempt_id and e.grader != "owner"
    ]
    return grades[-1] if grades else None


def self_mark_state(record: AttemptRecord, meta: AttemptMeta) -> str:
    if record.self_marked is not None:
        return "saved"
    if meta.self_mark_skipped_at or record.could_not_start:
        return "skipped"
    return "pending"


def grade_view(data: CourseData, record: AttemptRecord, item: Item, meta: AttemptMeta) -> GradeView:
    total = float(sum(c.points for c in item.private.criteria))
    common = {
        "max_score": total,
        "outcome": record.outcome,
        "verified": record.verified,
        "disputed": record.unverified_reason == "disputed",
    }
    if record.could_not_start:
        return GradeView(status="done", score=0.0, **common)
    grade = machine_grade(data, record.attempt_id)
    if grade is None:
        job = meta.grade_job
        status = "failed" if job and job.status == "failed" else "pending" if job else "none"
        return GradeView(status=status, error=job.error if job else None, **common)
    points = {c.id: c.points for c in item.private.criteria}
    if self_mark_state(record, meta) == "pending":
        return GradeView(status="done", grader=grade.grader, withheld=True, **common)
    return GradeView(
        status="done",
        grader=grade.grader,
        verdicts=[
            VerdictView(criterion_id=v.id, met=v.met, quote=v.quote)
            for v in grade.criteria_verdicts
        ],
        score=float(sum(points.get(v.id, 0.0) for v in grade.criteria_verdicts if v.met)),
        named_error=grade.named_error,
        error_severity=grade.error_severity,
        correction_hint=grade.correction_hint,
        uncertain=grade.uncertain,
        **common,
    )


def reveal_view(item: Item, attempt_id: str) -> RevealView:
    private = item.private
    return RevealView(
        reference_markdown=private.reference,
        worked_solution_markdown=private.worked_solution,
        criteria=[CriterionView(id=c.id, text=c.text, points=c.points) for c in private.criteria],
        criteria_source=private.criteria_source,
        option_explanations=private.option_explanations,
        correct_choice=private.mcq_key,
        correct_choice_text=next((c.text for c in item.choices if c.id == private.mcq_key), None),
        choices=list(item.choices) if item.form == "mcq" else None,
        numeric_answer=private.numeric_answer,
        ordering_solution=canonical_steps(item, attempt_id) if has_steps(item) else None,
    )


def answer_view(data: CourseData, attempt_id: str, meta: AttemptMeta) -> AnswerView | None:
    raw = read_json(data.paths.answer_dir(attempt_id) / "answer.json")
    if raw is None:
        return None
    answer = StoredAnswer.model_validate(raw)
    base = f"/courses/{data.course_id}/study/attempts/{attempt_id}/images/"
    return AnswerView(
        markdown=answer.markdown,
        images=[base + name for name in [*answer.images, *meta.photos]],
        choice=answer.choice,
        numeric=answer.numeric,
        ordering=answer.ordering,
        could_not_start=answer.could_not_start,
    )


def stage_of(record: AttemptRecord, grade: GradeView, meta: AttemptMeta, expected: bool) -> str:
    """revealed: self-mark outstanding; graded: self-mark done, machine grade pending or failed;
    correcting: the grade shows an error and one correction is expected; done otherwise."""
    if record.committed_at is None:
        return "issued"
    if not record.revealed:
        if record.could_not_start or record.confidence is not None or meta.paper_set:
            return "rated"
        return "committed"
    if self_mark_state(record, meta) == "pending":
        return "revealed"
    if grade.status in ("pending", "failed"):
        return "graded"
    if expected:
        return "correcting"
    return "done"


def attempt_view(data: CourseData, attempt_id: str) -> AttemptView:
    record = data.record(attempt_id)
    item = data.item_of(record)
    meta = read_meta(data.paths, attempt_id)
    committed = record.committed_at is not None
    grade = grade_view(data, record, item, meta) if committed else None
    expected = bool(grade) and _expects_correction(record, item, grade)
    # One correction; a wrong MCQ choice must be corrected until the right option is chosen.
    expected = expected and (
        meta.correction is None or (item.form == "mcq" and not meta.correction.success)
    )
    levels = [h.level for h in data.state.help if h.attempt_id == attempt_id]
    return AttemptView(
        attempt_id=attempt_id,
        course_id=data.course_id,
        stage=stage_of(record, grade, meta, expected) if grade else "issued",
        mode=record.mode or "new",
        variant=record.variant,
        item=attempt_item_view(
            item, attempt_id, record.mode or "new", record.variant, data.materials
        ),
        help_used=list(dict.fromkeys([*record.help_before_commit, *levels])),
        help=[HelpView(**h.model_dump()) for h in meta.help],
        answer=answer_view(data, attempt_id, meta) if committed else None,
        confidence=record.confidence,
        reveal=reveal_view(item, attempt_id) if committed and record.revealed else None,
        criteria_met=record.self_marked,
        self_mark=self_mark_state(record, meta),
        grade=grade if committed and record.revealed else None,
        correction=CorrectionView(**meta.correction.model_dump(exclude={"at"}))
        if meta.correction
        else None,
        correction_allowed=expected and record.revealed,
        # Before the commit, help is only in the side record; replay folds it in at commit.
        assisted=record.assisted or any(h.before_commit for h in meta.help),
        paper=meta.paper_set is not None,
        mock_id=meta.mock_id,
        worksheet_id=meta.worksheet_id,
        issued_at=record.issued_at.isoformat() if record.issued_at else None,
        committed_at=record.committed_at.isoformat() if record.committed_at else None,
    )


def _expects_correction(record: AttemptRecord, item: Item, grade: GradeView) -> bool:
    if record.could_not_start or grade.disputed:
        return False
    if grade.status == "done" and not grade.withheld and grade.score is not None:
        return bool(grade.named_error) or grade.score < grade.max_score
    if grade.status == "none" and record.self_marked is not None:
        return set(record.self_marked) != item.private.criterion_ids()
    return False
