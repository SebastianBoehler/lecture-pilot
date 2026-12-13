"""Practice items: a visible stem plus a private block that never leaves the server pre-commit."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Literal

from pydantic import Field, model_validator

from lecturepilot.study.records import NonEmpty, StrictRecord, unique

ItemForm = Literal["free_response", "derivation", "numeric", "mcq", "ordering", "recall", "explain"]
ItemOrigin = Literal["past_exam", "exercise_sheet", "generated"]
ItemStatus = Literal["active", "flagged", "quarantined", "sealed"]
PositiveInt = Annotated[int, Field(ge=1)]
NonNegative = Annotated[float, Field(ge=0)]

# What a criterion checks (`facet`) and how (`check`). Facets are a fixed set; a rubric with
# facets is a task spec: "applied" is read from it, never from the answer form or issue mode.
Facet = Literal["recall", "explain", "apply", "transfer", "discriminate"]
FACETS: tuple[str, ...] = ("recall", "explain", "apply", "transfer", "discriminate")
APPLIED_FACETS = frozenset({"apply", "transfer"})
RESULT_FORMS = frozenset({"numeric", "mcq", "ordering"})  # a result a check can decide
CriterionCheck = Literal["result", "reasoning"]  # result: decidable by a key, number or order
# Legacy rubrics (no facets): problem-solving forms and past-exam items count as applied.
APPLIED_FORMS: frozenset[str] = frozenset({"free_response", "derivation", "numeric"})


class Anchor(StrictRecord):
    """A page reference into an uploaded material (by content digest)."""

    material_digest: NonEmpty
    page: PositiveInt
    page_end: PositiveInt | None = None


class RubricCriterion(StrictRecord):
    """One idea unit. `id` is semantic (derived from the text at ingestion): a criterion whose
    meaning changes gets a new id. `None` metadata marks a legacy rubric: facet unknown,
    check unknown, credited to every concept of the item."""

    id: NonEmpty
    text: NonEmpty
    points: NonNegative
    check: CriterionCheck | None = None
    facet: Facet | None = None
    concept_id: str | None = None  # None (or a merged-away concept): every item concept
    required: bool = True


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
    answer_expression: str | None = None  # final symbolic answer (restricted math grammar)
    answer_unit: str | None = None  # unit of numeric_answer (pint name, e.g. "m/s")

    @model_validator(mode="after")
    def _unique_criteria(self) -> ItemPrivate:
        unique([c.id for c in self.criteria], "criterion id")
        if not any(c.required for c in self.criteria):
            raise ValueError("a rubric needs at least one required criterion")
        return self

    def criterion_ids(self) -> frozenset[str]:
        return frozenset(c.id for c in self.criteria)

    def required_ids(self) -> frozenset[str]:
        return frozenset(c.id for c in self.criteria if c.required)

    def criteria_digest(self) -> str:
        """Digest of the rubric's meaning (ids, texts, points, checks, facets, required); an
        attempt binds it at issue so later reclassification cannot rewrite past credit. The
        concept mapping is metadata like an item's tags: it follows concept merges."""
        rows = [c.model_dump(mode="json", exclude={"concept_id"}) for c in self.criteria]
        canonical = json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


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
    final_answer: Literal["number", "expression"] | None = None  # the final-answer field
    asks_working: bool = False  # a result-form item that also grades the working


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
        if self.form in ("mcq", "ordering") and self.private.answer_expression is not None:
            raise ValueError("choice and ordering items carry no answer expression")
        return self

    def criterion_concepts(self, criterion: RubricCriterion) -> list[str]:
        """The concepts a criterion credits: its mapped concept while the item still carries
        it (merges retag items in place), else every concept of the item."""
        if criterion.concept_id in self.concept_ids:
            return [criterion.concept_id]
        return list(self.concept_ids)

    @property
    def facets(self) -> frozenset[str]:
        """Facets the task spec checks (empty for a legacy rubric: facet unknown)."""
        return frozenset(c.facet for c in self.private.criteria if c.facet)

    @property
    def applied(self) -> bool:
        if self.facets:
            return bool(self.facets & APPLIED_FACETS)
        return self.form in APPLIED_FORMS or self.origin == "past_exam"

    @property
    def asks_working(self) -> bool:
        """A numeric or choice item whose rubric judges more than the result: a correct
        result without working leaves those criteria unmet or unclear."""
        criteria = self.private.criteria
        if self.form not in RESULT_FORMS:
            return False
        legacy = len(criteria) == 1 and criteria[0].check is None
        return not legacy and any(c.check != "result" and c.required for c in criteria)

    @property
    def final_answer(self) -> Literal["number", "expression"] | None:
        if self.form == "numeric":
            return "number"
        return "expression" if self.private.answer_expression else None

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
            final_answer=self.final_answer,
            asks_working=self.asks_working,
        )
