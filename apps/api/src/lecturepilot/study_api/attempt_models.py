"""Wire models of the attempt lifecycle (docs/study-api.md, "Attempt lifecycle")."""

from __future__ import annotations

from typing import Literal

from lecturepilot.study.verdicts import ImageRegion
from lecturepilot.study.items import McqChoice
from lecturepilot.study_api.item_wire import ItemView, Wire

Stage = Literal["issued", "committed", "rated", "revealed", "graded", "correcting", "done"]
Severity = Literal["minor", "major", "conceptual"]


class AnswerView(Wire):
    markdown: str = ""
    images: list[str] = []  # API-relative URLs
    choice: str | None = None
    numeric: str | None = None
    ordering: list[str] | None = None
    could_not_start: bool = False


class HelpView(Wire):
    level: str
    content_markdown: str
    source_item_id: str | None = None
    before_commit: bool
    at: str | None = None


class CriterionView(Wire):
    id: str
    text: str
    points: float
    facet: str | None = None  # recall | explain | apply | transfer | discriminate (null: legacy)
    required: bool = True


class RevealView(Wire):
    """Post-commit only: the reference, its criteria and the keys."""

    reference_markdown: str | None = None
    worked_solution_markdown: str | None = None
    criteria: list[CriterionView]
    criteria_source: str
    option_explanations: dict[str, str] | None = None
    correct_choice: str | None = None
    correct_choice_text: str | None = None
    choices: list[McqChoice] | None = None  # MCQ options, also for the without_choices variant
    numeric_answer: float | None = None
    ordering_solution: list[str] | None = None


class VerdictView(Wire):
    criterion_id: str
    met: bool
    quote: str | None = None
    outcome: Literal["met", "unmet", "unclear", "not_elicited"]  # only met earns credit
    basis: str | None = None  # deterministic | quote | region | judgement | owner
    region: ImageRegion | None = None  # where on the answer image a judgement was found


class GradeView(Wire):
    status: Literal["pending", "done", "failed", "none"]
    grader: Literal["deterministic", "model", "owner"] | None = None
    verdicts: list[VerdictView] = []
    score: float | None = None
    max_score: float
    named_error: str | None = None
    error_severity: Severity | None = None
    correction_hint: str | None = None
    uncertain: bool = False
    disputed: bool = False
    outcome: str | None  # null while withheld
    verified: bool
    withheld: bool = False
    dispute_allowed: bool = False
    error: str | None = None


class CorrectionView(Wire):
    markdown: str
    choice: str | None = None
    success: bool | None
    feedback_markdown: str


class CorrectionResult(Wire):
    success: bool | None  # None: could not be checked (no model); the plan moves on
    feedback_markdown: str


class AttemptView(Wire):
    attempt_id: str
    course_id: str
    stage: Stage
    mode: str
    variant: str
    item: ItemView
    help_used: list[str]
    help: list[HelpView]
    answer: AnswerView | None = None
    confidence: int | None = None
    reveal: RevealView | None = None
    criteria_met: list[str] | None = None
    self_mark: Literal["pending", "saved", "skipped", "not_needed"]
    grade: GradeView | None = None
    correction: CorrectionView | None = None
    correction_allowed: bool = False
    worked_help_available: bool = False  # after a failed correction: worked step/example exist
    assisted: bool
    paper: bool = False
    mock_id: str | None = None
    worksheet_id: str | None = None
    issued_at: str | None = None
    committed_at: str | None = None
