"""Step 2: one structured call per file assigns its role, pairing and detected date."""

from __future__ import annotations

import asyncio
import re
from typing import Literal

from lecturepilot.study.ingest.artifacts import artifact_key
from lecturepilot.study.ingest.calls import Output, StepRunner, parser, schema
from lecturepilot.study.ingest.model_client import ModelRequest, PageImage
from lecturepilot.study.ingest.page_store import read_page_image, read_page_text
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import PageManifest

ROLE_PROMPT = "role-v2"
FIRST_PAGES = 2
FIRST_PAGE_CHARS = 4_000
_DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")

Role = Literal[
    "slides",
    "script",
    "notes",
    "exercise_sheet",
    "solution",
    "past_exam",
    "past_exam_solution",
    "formula_sheet",
    "other",
]

INSTRUCTIONS = """You classify one uploaded file of a university course for an exam-preparation tool.
Choose exactly one role:
- slides: lecture slides
- script: lecture script, lecture notes by the lecturer, textbook chapters
- notes: the student's own notes or summaries
- exercise_sheet: problem sets, homework or tutorial sheets (tasks without full solutions)
- solution: solutions to an exercise sheet
- past_exam: an old exam, retake or official mock exam paper (tasks)
- past_exam_solution: solutions or the marking scheme of an old exam
- formula_sheet: a formula collection or permitted exam aid
- other: anything else
Review questions, study or comprehension questions, recap quizzes and question lists from
lectures or tutorials are exercise_sheet, even without points or solutions. Choose past_exam only
when the file itself presents it as an exam (Klausur, Prüfung, exam, retake, mock exam) or shows
exam rules such as duration, total points or permitted aids; a semester, date or lecturer header
alone never makes a file a past exam. Files whose names differ only by a number (sheet 3, sheet
4) normally share one role.
If the file solves another file, set pairs_with to that file's exact path from the list of
other files; otherwise null. Set detected_date to the date the file states for the exam or
sheet (YYYY, YYYY-MM or YYYY-MM-DD), else null. Never guess a date. Keep reason short."""


class RoleOutput(Output):
    role: Role
    pairs_with: str | None
    detected_date: str | None
    reason: str


def role_key(manifest: PageManifest) -> str:
    return artifact_key("role", ROLE_PROMPT, manifest.digest, manifest.path, manifest.kind)


async def classify_role(
    runner: StepRunner,
    paths: KnowledgePaths,
    manifest: PageManifest,
    other_paths: list[str],
) -> dict:
    others = [p for p in other_paths if p != manifest.path]

    def check(output: RoleOutput) -> None:
        if output.pairs_with is not None and output.pairs_with not in others:
            raise ValueError("pairs_with must be null or one of the listed file paths")
        if output.detected_date is not None and not _DATE.fullmatch(output.detected_date):
            raise ValueError("detected_date must be YYYY, YYYY-MM or YYYY-MM-DD")

    key = role_key(manifest)
    found = await runner.cached("role", key)
    if found is not None:
        return found["output"]
    text, images = await asyncio.to_thread(_first_pages, paths, manifest)
    prompt = (
        f"File path: {manifest.path}\nFile kind: {manifest.kind}\n"
        f"Pages: {manifest.page_count}\n"
        f"Other files in this course:\n" + "\n".join(f"- {p}" for p in others) + "\n\n"
        f"First pages:\n{text or '(no extracted text)'}"
    )
    request = ModelRequest(
        step="role",
        instructions=INSTRUCTIONS,
        context="",
        prompt=prompt,
        schema=schema(RoleOutput),
        images=images,
        validate=parser(RoleOutput, check),
        max_tokens=2_000,
        tier="utility",
    )
    record = await runner.call(request, key)
    return record["output"]


def _first_pages(paths: KnowledgePaths, manifest: PageManifest) -> tuple[str, tuple]:
    """A classification preview: the first pages' text, plus page 1 rendered if text is thin."""
    pages = min(FIRST_PAGES, manifest.pages_extracted)
    text = "\n\n".join(
        f"=== page {n} ===\n{read_page_text(paths, manifest.digest, n)}"
        for n in range(1, pages + 1)
    )[:FIRST_PAGE_CHARS]
    images: tuple[PageImage, ...] = ()
    if pages and manifest.images and len(text.strip()) < 200:
        png = read_page_image(paths, manifest.digest, 1)
        images = (PageImage("Rendered page 1:", png),) if png else ()
    return text, images
