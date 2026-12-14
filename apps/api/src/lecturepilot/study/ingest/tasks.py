"""Step 4a: extract every task of an exercise sheet or past exam, verbatim, window by window."""

from __future__ import annotations

from typing import Literal

from lecturepilot.study.ingest.artifacts import artifact_key
from lecturepilot.study.ingest.calls import Output, StepRunner, parser, schema
from lecturepilot.study.ingest.model_client import ModelRequest
from lecturepilot.study.ingest.notation import check_texts
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import PageManifest
from lecturepilot.study.ingest.windows import (
    Window,
    check_page_coverage,
    file_windows,
    window_bounds,
    window_payload,
)

TASK_PROMPT = "tasks-v4"
TASK_WINDOW_PAGES = 4

INSTRUCTIONS = """You extract every task from pages of one exam or exercise sheet, verbatim.
- Copy task text exactly. Write mathematics as LaTeX between $...$ (display: $$...$$).
  Never solve, shorten, paraphrase or translate.
- Exception: a student's recollection of an exam (exam protocol, "Gedächtnisprotokoll",
  narrated as "I was asked ...", "after my answer he wanted ..."). Restate each question
  the examiner asked as a direct exam question in the document's language, keeping every
  asked detail. Drop narration about the student's own answers, feelings or the grade.
  Never add content that was not asked.
- Every task must be answerable on its own. Keep everything it refers to: given data,
  tables (as Markdown), listed sentences, examples or cases to compare ("the following
  sentences"), and setup printed once for several tasks (such as a training corpus or a
  scenario). Copy such shared setup verbatim into the stem of each task that uses it.
- When a task refers back to an earlier one ("ihre VDF", "this distribution", "the method
  above"), insert what it refers to in square brackets right after the reference, taken
  from the earlier task: "Was ist ihre [die der Hyperexponentialverteilung] VDF?". Such
  bracketed insertions are the only words you may add.
- One task per numbered task as printed (label such as "Aufgabe 3" or "Problem 2").
  Shared text goes into stem; subparts (a), (b), ... go into subparts with their own
  verbatim text and points. Multiple-choice options go into choices with the printed ids
  (A, B, ...) and are left out of the stem.
- points: as printed, else null. form: mcq if there are choices; numeric if one number is
  asked; derivation for proofs or derivations; explain for explanations or definitions;
  recall for pure recall; ordering for ordering steps; otherwise free_response.
  est_minutes: realistic exam working time.
- Only extract tasks that START on an owned page. Context pages only complete a task that
  continues there. Do not extract a task that started before the owned pages.
- pages: list every owned page exactly once with the labels of tasks on it, or a short
  no_item_reason such as "cover page", "instructions", "blank page" or
  "continuation of an earlier task"."""

Form = Literal["free_response", "derivation", "numeric", "mcq", "ordering", "recall", "explain"]


class SubpartOut(Output):
    label: str
    stem: str
    points: float | None


class ChoiceOut(Output):
    id: str
    text: str


class TaskOut(Output):
    label: str
    stem: str
    subparts: list[SubpartOut]
    choices: list[ChoiceOut]
    points: float | None
    form: Form
    start_page: int
    end_page: int
    est_minutes: int
    difficulty_hint: Literal["easy", "medium", "hard"] | None


class PageOut(Output):
    page: int
    labels: list[str]
    no_item_reason: str | None


class TaskWindowOut(Output):
    tasks: list[TaskOut]
    pages: list[PageOut]


def task_key(manifest: PageManifest, window: Window) -> str:
    return artifact_key("tasks", TASK_PROMPT, manifest.digest, window_bounds(window))


def _check(window: Window):
    def check(output: TaskWindowOut) -> None:
        check_page_coverage(output.pages, window)
        labels = [t.label.strip() for t in output.tasks]
        if len(set(labels)) != len(labels) or not all(labels):
            raise ValueError("task labels must be unique and non-empty")
        for task in output.tasks:
            if task.start_page not in window.owned:
                raise ValueError(f"task {task.label} must start on an owned page")
            if not task.start_page <= task.end_page <= window.end + window.after:
                raise ValueError(f"task {task.label} has an invalid page range")
            if not task.stem.strip() and not task.subparts:
                raise ValueError(f"task {task.label} has no text")
            if (task.form == "mcq") != bool(task.choices) or len(task.choices) == 1:
                raise ValueError(f"task {task.label}: mcq needs two or more choices, others none")
            if len({c.id for c in task.choices}) != len(task.choices):
                raise ValueError(f"task {task.label} repeats a choice id")

    return check


async def extract_tasks(
    runner: StepRunner, paths: KnowledgePaths, manifest: PageManifest, role: str
) -> list[dict]:
    """One artifact per window; returns them in page order."""
    results = []
    for window in await file_windows(paths, manifest, TASK_WINDOW_PAGES):
        key = task_key(manifest, window)
        record = await runner.cached("tasks", key, check_texts)  # garbled text is redone
        if record is None:
            text, images = await window_payload(paths, manifest, window)
            request = ModelRequest(
                step="tasks",
                instructions=INSTRUCTIONS,
                context="",
                prompt=(
                    f"File: {manifest.path} ({role.replace('_', ' ')}), "
                    f"{manifest.page_count} pages.\n"
                    f"Owned pages: {window.start}-{window.end}.\n\n{text}"
                ),
                schema=schema(TaskWindowOut),
                images=images,
                validate=parser(TaskWindowOut, _check(window)),
            )
            record = await runner.call(
                request,
                key,
                extra={"start": window.start, "end": window.end},
                tolerate=parser(TaskWindowOut, text=False),  # kept if no model can redo it
            )
        results.append(record)
    return results
