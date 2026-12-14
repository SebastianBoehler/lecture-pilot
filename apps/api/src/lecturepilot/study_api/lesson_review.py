"""One check and at most one repair for every lesson, before the learner sees it.

A strong reviewer (the `review` tier) reads the written lesson next to the course pages it
was written from and lists its critical problems: statements that are false, contradict
the course, drop a condition the statement needs, or worked numbers that do not add up.
Each problem quotes the lesson, so a finding the lesson does not contain is rejected. If
any remain, the writer gets one stateless repair call (the lesson plus the findings) whose
output passes the same lesson validation. No second check: the repaired lesson is served.
"""

from __future__ import annotations

from dataclasses import replace

from pydantic import BaseModel, ConfigDict

from lecturepilot.llm.provider_json_schema import provider_json_schema
from lecturepilot.study_api.lessons import LessonInputs, lesson_call
from lecturepilot.study_api.model_seam import StudyCall

INSTRUCTIONS = """You check one lesson for a beginner before it is shown to them.
The course pages are authoritative for definitions, notation and conventions.
List only critical problems:
- a statement that is false, or that contradicts the course pages;
- a rule or definition stated without a condition it needs (e.g. independence, p > 0,
  a range of validity), so that a learner would apply it where it fails;
- a worked example or check whose numbers or steps do not add up.
For each, quote the lesson's exact words (a short phrase), say what is wrong and give the
correct statement in the course's terms. Ignore style, length and anything merely
imprecise but not misleading. An empty list is the expected result for a sound lesson."""


class ProblemOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote: str
    problem: str
    correction: str


class ReviewOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    problems: list[ProblemOut]


def _norm(text: str) -> str:
    return " ".join(text.replace("$", " ").split()).casefold()


def review_call(inputs: LessonInputs, markdown: str) -> StudyCall:
    pages = [f"--- {e.path} p.{e.page}\n{e.text}" for e in inputs.excerpts]
    lesson = _norm(markdown)

    def check(output: dict) -> dict:
        parsed = ReviewOut.model_validate(output)
        missing = [p.quote for p in parsed.problems if _norm(p.quote) not in lesson]
        if missing:
            raise ValueError(f"quote the lesson's exact words; not found: {missing[:3]}")
        return parsed.model_dump()

    return StudyCall(
        stage="study.lesson-review",
        instructions=INSTRUCTIONS,
        context=f"Topic: {inputs.concept.title}\n\nCourse pages:\n" + "\n".join(pages),
        prompt="Lesson:\n\n" + markdown,
        schema=provider_json_schema(ReviewOut),
        validate=check,
        tier="review",
    )


def repair_call(inputs: LessonInputs, markdown: str, problems: list[dict]) -> StudyCall:
    """The lesson call again (same context, same validation), with the previous version and
    the findings after the cache boundary."""
    findings = "\n".join(
        f"- “{p['quote']}”: {p['problem']} Correct: {p['correction']}" for p in problems
    )
    call = lesson_call(inputs)
    prompt = (
        f"{call.prompt}\n\nYour previous version of this lesson:\n\n{markdown}\n\n"
        f"A reviewer found these problems. Rewrite the lesson so each is fixed; keep "
        f"everything else as it was:\n{findings}"
    )
    return replace(call, stage="study.lesson-repair", prompt=prompt)
