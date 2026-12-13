"""Serve a set's question or solution sheet as PDF (TeX worker or compiler service, never in
the API process) or as the print-optimised HTML view.

`?format=html` always returns the HTML view. Without it the PDF is compiled once per sheet
content (the compiler caches by source fingerprint); when no TeX renderer is available, or
the sheet cannot be typeset even as plain text, the same URL returns the HTML view with
`X-LecturePilot-Renderer: html` and a reason header.
"""

from __future__ import annotations

import logging

from fastapi import Response
from fastapi.responses import HTMLResponse

from lecturepilot.sources.latex_compilation_client import LatexCompilationError
from lecturepilot.sources.latex_document_compilation import compile_latex_document
from lecturepilot.study_api.attempt_views import load
from lecturepilot.study_api.paper_sheet import Sheet, SheetEntry, html_source, tex_source
from lecturepilot.study_api.store import StudyStore

log = logging.getLogger(__name__)
HTML_CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
compile_pdf = compile_latex_document  # tests replace this seam


def build_sheet(
    store: StudyStore,
    course_id: str,
    set_id: str,
    item_ids: list[str],
    attempts: dict[str, str],
    *,
    title: str,
    minutes: int | None,
    worked_example_ids: list[str] = (),
) -> Sheet:
    data = load(store, course_id)
    entries = []
    for number, item_id in enumerate(item_ids, start=1):
        record = data.record(attempts[item_id])
        entries.append(SheetEntry(number, data.item_of(record), record.attempt_id, record.variant))
    examples = [i for i in (data.snapshot.item(x) for x in worked_example_ids) if i is not None]
    language = "de" if store.course(course_id).language.lower().startswith("de") else "en"
    return Sheet(title, language, minutes, entries, examples)


def _html(sheet: Sheet, solutions: bool, reason: str | None) -> HTMLResponse:
    headers = {"X-LecturePilot-Renderer": "html", "Content-Security-Policy": HTML_CSP}
    if reason:
        headers["X-LecturePilot-Renderer-Reason"] = reason
    return HTMLResponse(html_source(sheet, solutions=solutions), headers=headers)


def sheet_response(
    store: StudyStore, course_id: str, set_id: str, sheet: Sheet, *, solutions: bool, fmt: str
) -> Response:
    if fmt == "html":
        return _html(sheet, solutions, None)
    name = "solutions.pdf" if solutions else "questions.pdf"
    output = store.paths(course_id).pdf_dir(set_id) / name
    output.parent.mkdir(parents=True, exist_ok=True)
    reason = None
    for markup in (True, False):
        try:
            path = compile_pdf(
                source=tex_source(sheet, solutions=solutions, markup=markup), output=output
            )
        except LatexCompilationError as error:
            if error.code == "compiler_unavailable":
                reason = "tex-unavailable"
                break
            log.warning("sheet %s did not typeset (markup=%s): %s", set_id, markup, error)
            reason = "tex-failed"
            continue
        return Response(
            path.read_bytes(),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'inline; filename="{set_id}-{name}"',
                "X-LecturePilot-Renderer": "tex",
                "Cache-Control": "private, no-store",
            },
        )
    return _html(sheet, solutions, reason)
