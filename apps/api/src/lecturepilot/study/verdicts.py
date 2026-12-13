"""Per-criterion grading verdicts carried by `Graded` events."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from lecturepilot.study.records import NonEmpty, StrictRecord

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
