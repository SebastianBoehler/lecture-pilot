"""Versioned learner events: a discriminated union persisted one JSON object per line."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Annotated, Literal, Union

from pydantic import (
    AwareDatetime,
    Field,
    StringConstraints,
    TypeAdapter,
    field_validator,
    model_validator,
)

from lecturepilot.study.records import NonEmpty, StrictRecord

EVENT_SCHEMA_VERSION = 1

# `lesson`: practice beside visible teaching (supported at most, never independent credit);
# `worksheet`: today's set printed and answered on paper.
IssueMode = Literal[
    "placement", "new", "review", "probe", "mixed", "lesson", "worksheet", "mock", "sealed_mock"
]
HelpLevel = Literal["prompt", "cue", "sibling_worked_example", "worked_step", "tutor", "solution"]
IssueVariant = Literal["standard", "without_choices"]


CriterionOutcome = Literal["met", "unmet", "unclear", "not_elicited"]
VerdictBasis = Literal["deterministic", "quote", "region", "judgement", "owner"]


class ImageRegion(StrictRecord):
    """Where on an answer image a judgement was found: image index, optional box (0..1)."""

    image: Annotated[int, Field(ge=0)]
    box: tuple[float, float, float, float] | None = None

    @model_validator(mode="after")
    def _box(self) -> ImageRegion:
        if self.box is not None:
            x0, y0, x1, y1 = self.box
            if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                raise ValueError("a region box is (x0, y0, x1, y1) within 0..1")
        return self


class CriterionVerdict(StrictRecord):
    """One criterion's outcome. Legacy grades carry only `met`; `outcome` adds `unclear`
    (evidence could not be located) and `not_elicited` (the answer was never asked for it).
    Only `met` earns credit; `met` mirrors `outcome == "met"`."""

    id: NonEmpty
    met: bool
    quote: str | None = None
    outcome: CriterionOutcome | None = None
    basis: VerdictBasis | None = None
    region: ImageRegion | None = None

    @model_validator(mode="after")
    def _consistent(self) -> CriterionVerdict:
        if self.outcome is not None and self.met != (self.outcome == "met"):
            raise ValueError("met must mirror outcome == 'met'")
        return self

    @property
    def result(self) -> str:
        return self.outcome or ("met" if self.met else "unmet")


class _EventBase(StrictRecord):
    schema_version: Literal[1] = EVENT_SCHEMA_VERSION
    event_id: NonEmpty
    ts: AwareDatetime
    course_id: NonEmpty
    item_id: str | None = None
    item_revision: Annotated[int, Field(ge=1)] | None = None
    session_id: NonEmpty

    @field_validator("ts")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        # Same-tzinfo datetimes compare and subtract on wall-clock time (wrong across DST),
        # so every stored timestamp is normalised to UTC.
        return value.astimezone(timezone.utc)

    def _require_item(self) -> None:
        if self.item_id is None or self.item_revision is None:
            raise ValueError(f"{type(self).__name__} requires item_id and item_revision")


class ItemIssued(_EventBase):
    """An item was shown to the learner; opens attempt `attempt_id`. `variant` is the
    presentation contract the attempt is bound to (an MCQ shown without its choices)."""

    type: Literal["item_issued"] = "item_issued"
    attempt_id: NonEmpty
    mode: IssueMode
    variant: IssueVariant = "standard"
    # The set an attempt belongs to and whether it is answered on paper are facts of the log,
    # not of a side file: guards and replay read them from here.
    mock_id: str | None = None
    worksheet_id: str | None = None
    paper: bool = False
    # What the attempt means is frozen at issue: the rubric (criteria, facets, mapping) and
    # the grading policy. Legacy issues carry neither: their facets replay as unknown.
    criteria_digest: str | None = None
    grader_policy: str | None = None

    @model_validator(mode="after")
    def _item(self) -> ItemIssued:
        self._require_item()
        return self


class HelpOpened(_EventBase):
    """Help was opened. `source_item_id` names an item whose solution the help exposed."""

    type: Literal["help_opened"] = "help_opened"
    level: HelpLevel
    before_commit: bool
    attempt_id: str | None = None
    source_item_id: str | None = None

    @model_validator(mode="after")
    def _attempt(self) -> HelpOpened:
        if self.before_commit and not self.attempt_id:
            raise ValueError("help opened before commit must name the open attempt")
        if self.level == "sibling_worked_example" and not self.source_item_id:
            raise ValueError("a sibling worked example must name its source item")
        return self


class AnswerCommitted(_EventBase):
    type: Literal["answer_committed"] = "answer_committed"
    attempt_id: NonEmpty
    answer_ref: NonEmpty
    # Digest of the stored answer bytes: the payload digest covers `answer_ref`, not the file.
    answer_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None
    could_not_start: bool
    elapsed_s: Annotated[int, Field(ge=0)]

    @model_validator(mode="after")
    def _item(self) -> AnswerCommitted:
        self._require_item()
        return self


class ConfidenceRated(_EventBase):
    type: Literal["confidence_rated"] = "confidence_rated"
    attempt_id: NonEmpty
    confidence: Annotated[int, Field(ge=1, le=4)]


class ReferenceRevealed(_EventBase):
    type: Literal["reference_revealed"] = "reference_revealed"
    attempt_id: NonEmpty


class SelfMarked(_EventBase):
    type: Literal["self_marked"] = "self_marked"
    attempt_id: NonEmpty
    criteria_met: list[NonEmpty]


class SelfMarkSkipped(_EventBase):
    """The learner chose not to self-mark (never on paper): the grade is published as is."""

    type: Literal["self_mark_skipped"] = "self_mark_skipped"
    attempt_id: NonEmpty


class Graded(_EventBase):
    type: Literal["graded"] = "graded"
    attempt_id: NonEmpty
    grader: Literal["deterministic", "model", "owner"]
    model: str | None = None
    criteria_verdicts: list[CriterionVerdict] = Field(min_length=1)
    named_error: str | None = None
    error_severity: Literal["minor", "major", "conceptual"] | None = None
    correction_hint: str | None = None
    score: Annotated[float, Field(ge=0)]
    uncertain: bool

    @field_validator("error_severity", mode="before")
    @classmethod
    def _legacy_severity(cls, value: object) -> object:
        return "conceptual" if value == "critical" else value  # pre-C3 name, same meaning

    @model_validator(mode="after")
    def _model_name(self) -> Graded:
        if (self.grader == "model") != bool(self.model):
            raise ValueError("model grades (and only model grades) name the model")
        if len({v.id for v in self.criteria_verdicts}) != len(self.criteria_verdicts):
            raise ValueError("duplicate criterion verdict")
        return self


class GradeDisputed(_EventBase):
    type: Literal["grade_disputed"] = "grade_disputed"
    attempt_id: NonEmpty
    reason: str | None = None


class GradeResolved(_EventBase):
    """Explicit adjudication. `overturned` records the owner's verdict as `criteria_met`."""

    type: Literal["grade_resolved"] = "grade_resolved"
    attempt_id: NonEmpty
    resolution: Literal["upheld", "overturned", "voided"]
    criteria_met: list[NonEmpty] | None = None

    @model_validator(mode="after")
    def _verdict(self) -> GradeResolved:
        if (self.resolution == "overturned") != (self.criteria_met is not None):
            raise ValueError("criteria_met is required exactly for overturned resolutions")
        return self


class CorrectionSubmitted(_EventBase):
    type: Literal["correction_submitted"] = "correction_submitted"
    attempt_id: NonEmpty
    success: bool | None = None


class ItemFlagged(_EventBase):
    type: Literal["item_flagged"] = "item_flagged"
    reason: NonEmpty

    @model_validator(mode="after")
    def _item(self) -> ItemFlagged:
        self._require_item()
        return self


class PlanOverridden(_EventBase):
    type: Literal["plan_overridden"] = "plan_overridden"
    # A per-entry skip needs a replayable entry identity first; it is not offered yet.
    action: Literal["skip_placement", "set_course_minutes"]
    minutes: Annotated[int, Field(ge=0)] | None = None
    note: str | None = None


class SessionStarted(_EventBase):
    type: Literal["session_started"] = "session_started"


class SessionEnded(_EventBase):
    type: Literal["session_ended"] = "session_ended"


StudyEvent = Annotated[
    Union[
        ItemIssued,
        HelpOpened,
        AnswerCommitted,
        ConfidenceRated,
        ReferenceRevealed,
        SelfMarked,
        SelfMarkSkipped,
        Graded,
        GradeDisputed,
        GradeResolved,
        CorrectionSubmitted,
        ItemFlagged,
        PlanOverridden,
        SessionStarted,
        SessionEnded,
    ],
    Field(discriminator="type"),
]

_ADAPTER: TypeAdapter[StudyEvent] = TypeAdapter(StudyEvent)


def parse_event_json(line: str | bytes) -> StudyEvent:
    """Strictly parse one serialised event (unknown type or schema version raises)."""
    return _ADAPTER.validate_json(line)


def dump_event_json(event: StudyEvent) -> str:
    """Serialise and prove the line parses back to the same event before anyone writes it."""
    line = event.model_dump_json()
    if parse_event_json(line) != event:
        raise ValueError(f"event {event.event_id} does not survive a JSON round trip")
    return line


def payload_digest(event: StudyEvent) -> str:
    """Digest of the event content without its envelope id and timestamp (retry-stable)."""
    payload = event.model_dump(mode="json", exclude={"event_id", "ts"})
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
