"""Step 5a: concept candidates with anchors from the full text of teaching material."""

from __future__ import annotations

import hashlib
from typing import Literal

from lecturepilot.study.ingest.artifacts import artifact_key, language_line
from lecturepilot.study.ingest.calls import Output, StepRunner, parser, schema
from lecturepilot.study.ingest.model_client import ModelRequest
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

CANDIDATE_PROMPT = "candidates-v2"
CANDIDATE_WINDOW_PAGES = 6

INSTRUCTIONS = """You list the examinable concepts taught on pages of one course document.
- A concept is one examinable idea a student studies as a unit, about one textbook subsection:
  a definition with its properties, a theorem with its use, a method/procedure or a problem
  type. Prefer specific concepts ("Convolution theorem") over chapters ("Chapter 3"), but fold
  examples, special cases, notation and side remarks into the concept they illustrate instead
  of listing them separately.
- Course organisation teaches nothing: schedules, deadlines, registration, admission, grading
  or exam rules, people and rooms are not concepts. Neither are pages that only list contents
  (table of contents, outline, agenda); give such pages a no_item_reason.
- title: short, in the course language. summary: one or two sentences in your own words.
  kind: fact, concept, procedure or problem_type. emphasis: 1 (mentioned), 2 (explained),
  3 (central: worked examples, boxed, repeated).
- anchors: the owned pages that teach it, each with a short verbatim quote (5-25 words)
  copied exactly from that page.
- Only list concepts taught on owned pages; context pages are for orientation.
- pages: every owned page exactly once with the titles of concepts on it, or a short
  no_item_reason such as "title slide", "outline", "references" or "blank page"."""


class AnchorOut(Output):
    page: int
    quote: str


class CandidateOut(Output):
    title: str
    summary: str
    kind: Literal["fact", "concept", "procedure", "problem_type"]
    emphasis: int
    anchors: list[AnchorOut]


class CandidateWindowOut(Output):
    candidates: list[CandidateOut]
    pages: list[PageOut]


def candidate_id(digest: str, window: Window, title: str) -> str:
    raw = f"{digest}\0{window.start}\0{title.strip().lower()}"
    return "cand-" + hashlib.sha256(raw.encode()).hexdigest()[:14]


def _check(window: Window):
    def check(output: CandidateWindowOut) -> None:
        check_page_coverage(output.pages, window)
        titles = [c.title.strip().lower() for c in output.candidates]
        if len(set(titles)) != len(titles) or not all(titles):
            raise ValueError("candidate titles must be unique and non-empty")
        for candidate in output.candidates:
            if not 1 <= candidate.emphasis <= 3:
                raise ValueError("emphasis must be 1, 2 or 3")
            if not candidate.anchors:
                raise ValueError(f"{candidate.title} needs at least one anchor")
            if any(anchor.page not in window.owned for anchor in candidate.anchors):
                raise ValueError(f"{candidate.title} anchors must cite owned pages")

    return check


async def extract_candidates(
    runner: StepRunner, paths: KnowledgePaths, manifest: PageManifest, language: str = "en"
) -> list[dict]:
    results = []
    for window in await file_windows(paths, manifest, CANDIDATE_WINDOW_PAGES):
        key = artifact_key(
            "candidates", CANDIDATE_PROMPT, manifest.digest, window_bounds(window), language
        )
        record = await runner.cached("candidates", key)
        if record is None:
            text, images = await window_payload(paths, manifest, window, only_sparse=True)
            request = ModelRequest(
                step="candidates",
                instructions=INSTRUCTIONS,
                context="",
                prompt=(
                    f"{language_line(language)}\n"
                    f"Document: {manifest.path}, {manifest.page_count} pages.\n"
                    f"Owned pages: {window.start}-{window.end}.\n\n{text}"
                ),
                schema=schema(CandidateWindowOut),
                images=images,
                validate=parser(CandidateWindowOut, _check(window)),
            )
            record = await runner.call(
                request, key, extra={"start": window.start, "end": window.end}
            )
        for candidate in record["output"]["candidates"]:
            candidate["id"] = candidate_id(manifest.digest, window, candidate["title"])
            candidate["digest"] = manifest.digest
        results.append(record)
    return results
