"""Build `AttemptView` and `GradeView` from the replayed state, the log and side files.

Stages: issued → committed → rated → revealed (self-mark outstanding) → graded (self-mark
done, machine grade still pending or failed) → correcting (a correction is expected) → done.
The grade's verdicts, score and named error are withheld until the learner saved or skipped
the self-mark, so the self-mark stays an independent calibration signal. An attempt the
answer key settled (MCQ, ordering, exact numeric) has no self-mark (`not_needed`).
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException

from lecturepilot.study.events import Graded, StudyEvent
from lecturepilot.study.grading import OWNER_ONLY
from lecturepilot.study.ingest.records import MaterialsFile
from lecturepilot.study.items import Item
from lecturepilot.study.knowledge import KnowledgeSnapshot
from lecturepilot.study.learner_state import AttemptRecord, LearnerState
from lecturepilot.study.publish import published
from lecturepilot.study.replay import replay
from lecturepilot.study.workflow import correction_due
from lecturepilot.study_api.answers import load_answer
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
from lecturepilot.study_api.help_content import choose_sibling
from lecturepilot.study_api.item_wire import attempt_item_view, canonical_steps, has_steps
from lecturepilot.study_api.paths import StudyPaths
from lecturepilot.study_api.store import StudyStore, now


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

    def item_or_none(self, record: AttemptRecord) -> Item | None:
        return self.snapshot.item_revision(record.item_id, record.item_revision)

    def item_of(self, record: AttemptRecord) -> Item:
        item = self.snapshot.item_revision(record.item_id, record.item_revision)
        if item is None:
            raise HTTPException(409, "The item of this attempt no longer exists.")
        return item


def load(store: StudyStore, course_id: str) -> CourseData:
    snapshot = store.require_snapshot(course_id)
    events = store.events(course_id)

    return CourseData(
        store=store,
        course_id=course_id,
        paths=store.paths(course_id),
        snapshot=snapshot,
        materials=store.materials(course_id),
        events=events,
        # raw `events` stay for writers
        state=replay(published(events), snapshot, now(), store.timezone()),
    )


def machine_grade(data: CourseData, attempt_id: str) -> Graded | None:
    grades = [
        e
        for e in data.events
        if isinstance(e, Graded) and e.attempt_id == attempt_id and e.grader != "owner"
    ]
    return grades[-1] if grades else None


def self_mark_state(record: AttemptRecord) -> str:
    if record.self_marked is not None:
        return "saved"
    if record.self_mark_skipped or record.could_not_start:
        return "skipped"
    return "not_needed" if record.keyed else "pending"


def grade_view(data: CourseData, record: AttemptRecord, item: Item, meta: AttemptMeta) -> GradeView:
    """The effective grade: after an adjudication its verdict and points, not the machine's.
    While the self-mark is pending nothing of the result is shown (`withheld`)."""
    total = float(sum(c.points for c in item.private.criteria))
    if record.could_not_start:
        return GradeView(
            status="done", score=0.0, max_score=total, outcome=record.outcome, verified=True
        )
    grade = machine_grade(data, record.attempt_id)
    job = meta.grade_job
    status = (
        "done"
        if grade is not None
        else "failed"
        if job and job.status == "failed"
        else "pending"
        if job
        else "none"
    )
    error = job.error if grade is None and job else None
    if self_mark_state(record) == "pending":
        return GradeView(
            status=status,
            grader=grade.grader if grade else None,
            max_score=total,
            outcome=None,
            verified=False,
            withheld=True,
            error=error,
        )
    disputed = record.unverified_reason == "disputed"
    owner_only = record.unverified_reason == OWNER_ONLY  # adjudicated, but no evidence
    common = {
        "max_score": total,
        "outcome": record.outcome,
        "verified": record.verified,
        "disputed": disputed,
        "error": error,
        "dispute_allowed": not (disputed or owner_only)
        and (grade is not None or record.self_marked is not None),
    }
    points = {c.id: c.points for c in item.private.criteria}
    quotes = {v.id: v for v in grade.criteria_verdicts} if grade else {}
    if record.verified or owner_only:
        met = set(record.criteria_met)
        return GradeView(
            status="done",
            grader="owner" if record.verdict_source in ("resolution", "owner") else grade.grader,
            verdicts=[
                _verdict_view(c.id, record, quotes.get(c.id), c.id in met)
                for c in item.private.criteria
            ],
            score=float(sum(points[c] for c in met if c in points)),
            named_error=record.named_error,
            error_severity=record.error_severity,
            correction_hint=record.correction_hint,
            **common,
        )
    if grade is None or record.unverified_reason == "voided":
        return GradeView(status=status if grade is None else "done", **common)
    return GradeView(  # the machine's proposal while it is uncertain or disputed
        status="done",
        grader=grade.grader,
        verdicts=[
            VerdictView(
                criterion_id=v.id,
                met=v.met,
                quote=v.quote,
                outcome=v.result,
                basis=v.basis,
                region=v.region,
            )
            for v in grade.criteria_verdicts
        ],
        score=float(sum(points.get(v.id, 0.0) for v in grade.criteria_verdicts if v.met)),
        named_error=grade.named_error,
        error_severity=grade.error_severity,
        correction_hint=grade.correction_hint,
        uncertain=grade.uncertain,
        **common,
    )


def _verdict_view(cid: str, record: AttemptRecord, machine, met: bool) -> VerdictView:
    """The effective outcome; location and basis only when the machine verdict agrees."""
    outcome = record.criterion_outcomes.get(cid) or ("met" if met else "unmet")
    same = machine is not None and machine.result == outcome
    return VerdictView(
        criterion_id=cid,
        met=met,
        quote=machine.quote if same else None,
        outcome=outcome,
        basis=machine.basis if same else ("owner" if record.verdict_source else None),
        region=machine.region if same else None,
    )


def reveal_view(item: Item, attempt_id: str) -> RevealView:
    private = item.private
    return RevealView(
        reference_markdown=private.reference,
        worked_solution_markdown=private.worked_solution,
        criteria=[
            CriterionView(id=c.id, text=c.text, points=c.points, facet=c.facet, required=c.required)
            for c in private.criteria
        ],
        criteria_source=private.criteria_source,
        option_explanations=private.option_explanations,
        correct_choice=private.mcq_key,
        correct_choice_text=next((c.text for c in item.choices if c.id == private.mcq_key), None),
        choices=list(item.choices) if item.form == "mcq" else None,
        numeric_answer=private.numeric_answer,
        ordering_solution=canonical_steps(item, attempt_id) if has_steps(item) else None,
    )


def answer_view(data: CourseData, attempt_id: str, meta: AttemptMeta) -> AnswerView | None:
    record = data.record(attempt_id)
    if record.committed_at is None:
        return None
    answer = load_answer(data.paths, record, paper=meta.paper_set is not None)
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
    if self_mark_state(record) == "pending":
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
    expected = bool(grade) and correction_due(record, item)
    levels = [h.level for h in data.state.help if h.attempt_id == attempt_id]
    return AttemptView(
        attempt_id=attempt_id,
        course_id=data.course_id,
        stage=stage_of(record, grade, meta, expected) if grade else "issued",
        mode=record.mode or "new",
        variant=record.variant,
        item=attempt_item_view(
            item,
            attempt_id,
            record.mode or "new",
            record.variant,
            data.materials,
            show_sources=committed and record.revealed,
        ),
        help_used=list(dict.fromkeys([*record.help_before_commit, *levels])),
        help=[HelpView(**h.model_dump()) for h in meta.help],
        answer=answer_view(data, attempt_id, meta) if committed else None,
        confidence=record.confidence,
        reveal=reveal_view(item, attempt_id) if committed and record.revealed else None,
        criteria_met=record.self_marked,
        self_mark=self_mark_state(record),
        grade=grade if committed and record.revealed else None,
        correction=CorrectionView(**meta.correction.model_dump(exclude={"at"}))
        if meta.correction
        else None,
        correction_allowed=expected and record.revealed,
        worked_help_available=_worked_help(data, item, meta),
        # Before the commit, help is only in the side record; replay folds it in at commit.
        assisted=record.assisted or any(h.before_commit for h in meta.help),
        paper=meta.paper_set is not None,
        mock_id=meta.mock_id,
        worksheet_id=meta.worksheet_id,
        issued_at=record.issued_at.isoformat() if record.issued_at else None,
        committed_at=record.committed_at.isoformat() if record.committed_at else None,
    )


def _worked_help(data: CourseData, item: Item, meta: AttemptMeta) -> bool:
    """After a correction that did not succeed: whether post-commit worked help has a sibling."""
    failed = meta.correction is not None and meta.correction.success is not True
    return failed and choose_sibling(data, item) is not None
