"""Practice items: a visible stem plus a private block that never leaves the server pre-commit."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from lecturepilot.study.records import NonEmpty, StrictRecord, unique

ItemForm = Literal["free_response", "derivation", "numeric", "mcq", "ordering", "recall", "explain"]
ItemOrigin = Literal["past_exam", "exercise_sheet", "generated"]
ItemStatus = Literal["active", "flagged", "quarantined", "sealed"]
PositiveInt = Annotated[int, Field(ge=1)]
NonNegative = Annotated[float, Field(ge=0)]

# Problem-solving forms count as "applied"; past-exam items count as exam-style.
APPLIED_FORMS: frozenset[str] = frozenset({"free_response", "derivation", "numeric"})


class Anchor(StrictRecord):
    """A page reference into an uploaded material (by content digest)."""

    material_digest: NonEmpty
    page: PositiveInt
    page_end: PositiveInt | None = None


class RubricCriterion(StrictRecord):
    id: NonEmpty
    text: NonEmpty
    points: NonNegative


class McqChoice(StrictRecord):
    id: NonEmpty
    text: NonEmpty


class ItemSubpart(StrictRecord):
    label: NonEmpty
    stem: NonEmpty
    points: NonNegative | None = None


class ItemPrivate(StrictRecord):
    """Reference, rubric and keys. Never serialised to the learner before commit."""

    reference: str | None = None
    criteria: list[RubricCriterion] = Field(min_length=1)
    criteria_source: Literal["reference", "generated"]
    worked_solution: str | None = None
    mcq_key: str | None = None
    option_explanations: dict[str, str] | None = None
    numeric_answer: float | None = None
    tolerance: NonNegative | None = None
    step_order: list[str] | None = None  # ordering: subpart labels in the solution's order

    @model_validator(mode="after")
    def _unique_criteria(self) -> ItemPrivate:
        unique([c.id for c in self.criteria], "criterion id")
        return self

    def criterion_ids(self) -> frozenset[str]:
        return frozenset(c.id for c in self.criteria)


class ItemPublicView(StrictRecord):
    """Everything the learner may see before committing an answer. No private fields exist."""

    id: str
    revision: int
    family_id: str
    concept_ids: list[str]
    form: ItemForm
    origin: ItemOrigin
    points: float | None
    est_minutes: int
    stem: str
    subparts: list[ItemSubpart]
    choices: list[McqChoice]
    anchors: list[Anchor]


class SealedItemError(PermissionError):
    """A sealed item was requested outside an authorised sealed-mock attempt."""


class Item(StrictRecord):
    id: NonEmpty
    revision: PositiveInt
    family_id: NonEmpty
    concept_ids: list[NonEmpty] = Field(min_length=1)
    form: ItemForm
    origin: ItemOrigin
    difficulty_hint: Literal["easy", "medium", "hard"] | None = None
    points: NonNegative | None = None
    est_minutes: PositiveInt
    stem: NonEmpty
    subparts: list[ItemSubpart] = Field(default_factory=list)
    choices: list[McqChoice] = Field(default_factory=list)
    anchors: list[Anchor] = Field(default_factory=list)
    private: ItemPrivate
    status: ItemStatus = "active"

    @model_validator(mode="after")
    def _form_contract(self) -> Item:
        unique(self.concept_ids, "concept id on item")
        unique([c.id for c in self.choices], "choice id")
        if self.form == "mcq":
            if len(self.choices) < 2:
                raise ValueError("mcq items need at least two visible choices")
            if self.private.mcq_key not in {c.id for c in self.choices}:
                raise ValueError("mcq_key must name exactly one visible choice")
        elif self.choices or self.private.mcq_key is not None:
            raise ValueError("only mcq items carry choices or an mcq_key")
        if self.form == "numeric" and self.private.numeric_answer is None:
            raise ValueError("numeric items need a private numeric_answer")
        return self

    @property
    def applied(self) -> bool:
        return self.form in APPLIED_FORMS or self.origin == "past_exam"

    @property
    def authentic(self) -> bool:
        return self.origin != "generated"

    def public_view(self, *, sealed_mock: bool = False) -> ItemPublicView:
        """Explicit allow-list copy; the view model has no field that could hold private data.
        A sealed item's stem is itself sealed: only a sealed-mock attempt may show it."""
        if self.status == "sealed" and not sealed_mock:
            raise SealedItemError(f"item {self.id} is sealed until the sealed mock")
        return ItemPublicView(
            id=self.id,
            revision=self.revision,
            family_id=self.family_id,
            concept_ids=list(self.concept_ids),
            form=self.form,
            origin=self.origin,
            points=self.points,
            est_minutes=self.est_minutes,
            stem=self.stem,
            subparts=list(self.subparts),
            choices=list(self.choices),
            anchors=list(self.anchors),
        )
