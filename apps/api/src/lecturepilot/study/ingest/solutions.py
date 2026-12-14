"""Step 4b: extract reference solutions verbatim from a paired solution file."""

from __future__ import annotations

from lecturepilot.study.ingest.artifacts import artifact_key
from lecturepilot.study.ingest.calls import Output, StepRunner, parser, schema
from lecturepilot.study.ingest.model_client import ModelRequest
from lecturepilot.study.ingest.notation import check_texts
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import PageManifest
from lecturepilot.study.ingest.tasks import PageOut
from lecturepilot.study.ingest.windows import (
    Window,
    check_page_coverage,
    file_windows,
    window_bounds,
    window_payload,
)

SOLUTION_PROMPT = "solutions-v3"
SOLUTION_WINDOW_PAGES = 4

INSTRUCTIONS = """You extract reference solutions from pages of one solution file, verbatim.
- Copy the solution text exactly, including every step. Write mathematics as LaTeX between
  $...$ (display: $$...$$). Never add, correct, shorten or translate.
- label must be one of the listed task labels of the solved file. Use one entry per task
  label per window; subpart solutions of one task go into that task's entry in order.
- Only extract text on owned pages. Context pages are for orientation only; a solution that
  continues onto a later page is extracted again by that page's window.
- mcq_key: the correct choice id if the task is multiple choice, else null.
  numeric_answer: the final number as a plain decimal (e.g. "0.25"), only if the task asks
  for one number, else null; answer_unit: that number's unit in plain symbols (e.g. "m/s",
  "kJ", "degC"), null when it has none.
  final_expression: only if the task asks for one final formula or expression, that result
  in plain calculator syntax (e.g. "2*x*exp(x^2)", "y = 3*x - 1"), else null.
  step_order: only if the task asks to put its labelled steps or subparts in order, those
  labels in the correct order exactly as the solution gives it, else null. Never infer an
  order the solution does not state.
- pages: list every owned page exactly once with the labels solved on it, or a short
  no_item_reason such as "cover page" or "blank page"."""


class SolutionOut(Output):
    label: str
    reference: str
    mcq_key: str | None
    numeric_answer: str | None
    answer_unit: str | None
    final_expression: str | None
    step_order: list[str] | None
    start_page: int


class SolutionWindowOut(Output):
    solutions: list[SolutionOut]
    pages: list[PageOut]


def _check(window: Window, labels: list[str]):
    def check(output: SolutionWindowOut) -> None:
        check_page_coverage(output.pages, window)
        for solution in output.solutions:
            if solution.label not in labels:
                raise ValueError(f"unknown task label {solution.label!r}; use a listed label")
            if solution.start_page not in window.owned:
                raise ValueError(f"solution {solution.label} must start on an owned page")
            if not solution.reference.strip():
                raise ValueError(f"solution {solution.label} is empty")
        for page in output.pages:
            unknown = [label for label in page.labels if label not in labels]
            if unknown:
                raise ValueError(f"page {page.page} lists unknown labels {unknown}")

    return check


async def extract_solutions(
    runner: StepRunner,
    paths: KnowledgePaths,
    solution: PageManifest,
    task_labels: list[str],
) -> list[dict]:
    labels = sorted(set(task_labels))
    results = []
    for window in await file_windows(paths, solution, SOLUTION_WINDOW_PAGES):
        key = artifact_key(
            "solutions", SOLUTION_PROMPT, solution.digest, window_bounds(window), labels
        )
        record = await runner.cached("solutions", key, check_texts)  # garbled text is redone
        if record is None:
            text, images = await window_payload(paths, solution, window)
            request = ModelRequest(
                step="solutions",
                instructions=INSTRUCTIONS,
                context="",
                prompt=(
                    f"Solution file: {solution.path}, {solution.page_count} pages.\n"
                    f"Task labels of the solved file: {', '.join(labels) or '(none found)'}\n"
                    f"Owned pages: {window.start}-{window.end}.\n\n{text}"
                ),
                schema=schema(SolutionWindowOut),
                images=images,
                validate=parser(SolutionWindowOut, _check(window, labels)),
            )
            record = await runner.call(
                request,
                key,
                extra={"start": window.start, "end": window.end},
                tolerate=parser(SolutionWindowOut, text=False),  # kept if no model can redo it
            )
        results.append(record)
    return results
