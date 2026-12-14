"""Step 4c: grading criteria (idea units) per item, one isolated call per item.

Each call sees only its own task and reference, never another item's private data. Criteria
come from the authentic reference when one exists (`reference`); otherwise they are written
from the task, its own source pages and the course title, and marked `generated` for owner
review. The source pages resolve the course's abbreviations and notation (a bare stem such as
"the completeness relation of a VDF" is ambiguous without them).
"""

from __future__ import annotations

from typing import Literal

from lecturepilot.study.ingest.artifacts import artifact_key
from lecturepilot.study.ingest.calls import Output, StepRunner, parser, schema
from lecturepilot.study.ingest.glossary import glossary_lines
from lecturepilot.study.ingest.join import Draft
from lecturepilot.study.ingest.model_client import ModelRequest
from lecturepilot.study.ingest.notation import bare_latex
from lecturepilot.study.ingest.page_store import read_page_text
from lecturepilot.study.ingest.paths import KnowledgePaths

CRITERIA_PROMPT = "criteria-v3"
# Unreferenced tasks get their own version so adding source context re-derives only them.
UNREFERENCED_PROMPT = "criteria-unreferenced-v4"
SOURCE_LIMIT = 6_000

INSTRUCTIONS = """You write grading criteria (idea units) for one exam-style task.
- With a reference solution: every criterion is one checkable idea, step or result that the
  reference contains and a correct answer must show. Do not add requirements the reference
  does not contain.
- Without a reference: write the criteria a careful grader would use for this task in this
  course. Read abbreviations and symbols as the source pages and the course use them; never
  pick a meaning from another field.
- Phrase each criterion so a grader can verify it in a learner's answer. 1 to 10 criteria,
  in solution order, covering every subpart.
- If total points are given, criterion points must sum exactly to them, split by importance.
  Otherwise give each criterion 1 point.
- check: "result" only for the final answer itself (the chosen option, final number with its
  unit, final expression or step order), which an answer key decides; everything else
  (method, set-up, steps, justification) is "reasoning".
- facet, what the criterion shows: recall (reproduce a fact, definition or formula), explain
  (why or how: mechanism, justification), apply (carry out a method on this task), transfer
  (use an idea in a context the task explicitly changes), discriminate (choose which concept
  or method applies, or tell confusable ones apart).
- Require only what the task's wording asks for: the asked result, and the working or
  justification only when the task asks for it ("zeigen", "begründen", "herleiten", "mit
  Rechenweg", "explain", ...) or the points show it is expected. Context, extra examples,
  related formulas or remarks the reference adds beyond that are required: false or left out.
- required: false also for parts the task marks optional or as a bonus.
- Write every formula or symbol with sub/superscripts as LaTeX inside \\( ... \\), for example
  \\(p_{ij}(t)\\) or \\(E[W] = \\frac{E[X_W]}{\\lambda}\\); never leave LaTeX outside them."""


class CriterionOut(Output):
    text: str
    points: float
    check: Literal["result", "reasoning"]
    facet: Literal["recall", "explain", "apply", "transfer", "discriminate"]
    required: bool


class CriteriaOut(Output):
    criteria: list[CriterionOut]


def task_points(draft: Draft) -> float | None:
    task = draft.task
    if task["points"] is not None:
        return float(task["points"])
    parts = [s["points"] for s in task["subparts"]]
    if parts and all(p is not None for p in parts):
        return float(sum(parts))
    return None


def check_criteria(points: float | None, notation: bool = True):
    def check(output: CriteriaOut) -> None:
        if not 1 <= len(output.criteria) <= 10:
            raise ValueError("give between 1 and 10 criteria")
        if any(not c.text.strip() or c.points < 0 for c in output.criteria):
            raise ValueError("criteria need text and non-negative points")
        if not any(c.required for c in output.criteria):
            raise ValueError("at least one criterion must be required")
        for c in output.criteria if notation else ():
            if fragment := bare_latex(c.text):
                raise ValueError(f"put the math around {fragment!r} inside \\( \\): {c.text}")
        total = sum(c.points for c in output.criteria)
        if points is not None and abs(total - points) > 0.01:
            raise ValueError(f"criterion points sum to {total}, expected {points}")

    return check


def task_lines(draft: Draft) -> list[str]:
    points = task_points(draft)
    lines = [f"Task {draft.label}:", draft.task["stem"]]
    for subpart in draft.task["subparts"]:
        lines.append(f"({subpart['label']}) [{subpart['points']} points] {subpart['stem']}")
    for choice in draft.task["choices"]:
        lines.append(f"{choice['id']}) {choice['text']}")
    lines.append(f"Total points: {points if points is not None else 'not stated'}")
    return lines


def criteria_key(draft: Draft, source: str = "", course: str = "", terms: list = ()) -> str:
    if draft.reference:
        return artifact_key(
            "criteria", CRITERIA_PROMPT, draft.id, draft.task, draft.reference, task_points(draft)
        )
    # Glossary terms join the key only when present, so tasks without any keep their artifact.
    extra = (list(terms),) if terms else ()
    return artifact_key(
        "criteria",
        UNREFERENCED_PROMPT,
        draft.id,
        draft.task,
        task_points(draft),
        source,
        course,
        *extra,
    )


def source_pages(paths: KnowledgePaths, draft: Draft) -> str:
    """The task's own pages; same file, so nothing beyond what the task's paper shows."""
    pages = range(draft.task["start_page"], draft.task["end_page"] + 1)
    text = "\n\n".join(f"=== page {n} ===\n{read_page_text(paths, draft.digest, n)}" for n in pages)
    return text[:SOURCE_LIMIT]


async def derive_criteria(
    runner: StepRunner,
    draft: Draft,
    source: str = "",
    course: str = "",
    terms: list[tuple[str, str]] = (),
) -> dict:
    points = task_points(draft)
    lines = task_lines(draft)
    if draft.reference:
        lines += ["", "Reference solution:", draft.reference]
    else:
        lines += ["", "No reference solution is available."]
        if source:
            lines += ["", "Source pages of this task:", source]
        if terms:
            lines += ["", "Abbreviations as this course defines them:", glossary_lines(terms)]
    request = ModelRequest(
        step="criteria",
        instructions=INSTRUCTIONS,
        context=f"Course: {course}" if course and not draft.reference else "",
        prompt="\n".join(lines),
        schema=schema(CriteriaOut),
        validate=parser(CriteriaOut, check_criteria(points)),
        max_tokens=8_000,
        tier="utility",
    )
    terms = [] if draft.reference else list(terms)
    key = criteria_key(draft, source, course, terms)
    # Older or garbled notation is redone; if that fails, the saved criteria stay only when
    # they pass every other check (a wrong point total or empty criterion is never kept). An
    # item whose kept text is still garbled is not published (see assemble_items).
    lenient = parser(CriteriaOut, check_criteria(points, notation=False), text=False)
    record = await runner.call(request, key, tolerate=lenient)
    return record["output"]
