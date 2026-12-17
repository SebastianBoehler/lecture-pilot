import json

import pytest

from lecturepilot.sources import latex_compilation_client
from lecturepilot.sources.latex_compilation_client import LatexCompilationError

from lecturepilot.study.ingest.extract import extract_file, is_material
from lecturepilot.study.ingest.page_store import read_page_image, read_page_text
from lecturepilot.study.ingest.pages_text import text_pages
from lecturepilot.study.ingest.paths import KnowledgePaths

from ingest_helpers import add_file, indexed, make_course, make_pdf, make_png


@pytest.fixture
def course(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    layout, course_id = make_course(tmp_path)
    return layout, course_id, KnowledgePaths(layout, course_id)


def _extract(course, path):
    layout, course_id, paths = course
    files = indexed(layout, course_id)
    target = next(f for f in files if f.path == path)
    return extract_file(paths, target, files)


def test_pdf_extracts_every_page_with_text_and_image(course):
    pages = [f"Page {n} unique-marker-{n}" for n in range(1, 30)]
    add_file(course[0], course[1], "slides/week1.pdf", make_pdf(pages))
    manifest = _extract(course, "slides/week1.pdf")
    assert manifest.status == "ready" and manifest.images
    assert manifest.page_count == manifest.pages_extracted == 29
    for n in (1, 13, 29):
        assert f"unique-marker-{n}" in read_page_text(course[2], manifest.digest, n)
        assert read_page_image(course[2], manifest.digest, n).startswith(b"\x89PNG")


def test_pdf_extraction_through_the_bounded_worker(course, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "1")
    add_file(course[0], course[1], "exam.pdf", make_pdf(["A", "B", "C"]))
    manifest = _extract(course, "exam.pdf")
    assert (manifest.page_count, manifest.pages_extracted) == (3, 3)


def test_image_is_one_rendered_page(course):
    add_file(course[0], course[1], "photo.png", make_png())
    manifest = _extract(course, "photo.png")
    assert (manifest.page_count, manifest.pages_extracted, manifest.images) == (1, 1, True)


def test_long_text_is_paginated_without_losing_lines(course):
    lines = [f"line-{n}" for n in range(500)]
    add_file(course[0], course[1], "notes.md", "\n".join(lines))
    manifest = _extract(course, "notes.md")
    assert manifest.page_count == manifest.pages_extracted > 1
    text = "\n".join(
        read_page_text(course[2], manifest.digest, n) for n in range(1, manifest.page_count + 1)
    )
    assert text.split("\n") == lines


def test_text_pages_keep_every_character():
    text = "a\n\n" * 200 + "end"
    assert "\n".join(text_pages(text)) == text


def test_notebook_cells_and_outputs_become_text(course):
    notebook = {
        "cells": [
            {"cell_type": "markdown", "source": ["# Fourier"]},
            {"cell_type": "code", "source": "x = 1", "outputs": [{"text": ["42\n"]}]},
        ]
    }
    add_file(course[0], course[1], "lab.ipynb", json.dumps(notebook))
    manifest = _extract(course, "lab.ipynb")
    text = read_page_text(course[2], manifest.digest, 1)
    assert "# Fourier" in text and "x = 1" in text and "42" in text


def test_spreadsheet_uses_bounded_local_converter_by_default(course, monkeypatch):
    from io import BytesIO
    from openpyxl import Workbook

    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "1")
    book = Workbook()
    book.active.append(["Variable", "Value"])
    book.active.append(["Probability", 0.42])
    stream = BytesIO()
    book.save(stream)
    add_file(course[0], course[1], "sheet.xlsx", stream.getvalue())
    manifest = _extract(course, "sheet.xlsx")
    assert manifest.status == "ready", manifest.error
    assert "Probability" in read_page_text(course[2], manifest.digest, 1)


def test_invalid_office_fails_with_actionable_error(course, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "1")
    add_file(course[0], course[1], "sheet.docx", b"PK\x03\x04not-really")
    manifest = _extract(course, "sheet.docx")
    assert manifest.status == "failed" and "Office document" in manifest.error
    assert manifest.pages_extracted == 0


def test_tex_without_compiler_fails_per_file(course, monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise LatexCompilationError("TeX compiler is unavailable.", code="compiler_unavailable")

    monkeypatch.setattr(latex_compilation_client, "_request_compilation", unavailable)
    add_file(course[0], course[1], "script.tex", "\\documentclass{article}\\begin{document}x")
    add_file(course[0], course[1], "chapter.tex", "Included chapter")
    add_file(course[0], course[1], "macros.sty", "% macros")
    files = indexed(course[0], course[1])
    uploads = course[2].uploads
    assert [f.path for f in files if is_material(f, files, uploads)] == ["script.tex"]
    manifest = _extract(course, "script.tex")
    assert manifest.status == "failed" and "compiler" in manifest.error.lower()


def test_video_fails_with_an_actionable_message(course):
    add_file(course[0], course[1], "lecture.mp4", b"\x00\x00\x00\x18ftypmp42")
    manifest = _extract(course, "lecture.mp4")
    assert manifest.status == "failed" and "transcript" in manifest.error


def test_completed_extraction_is_reused(course, monkeypatch):
    add_file(course[0], course[1], "a.pdf", make_pdf(["one"]))
    first = _extract(course, "a.pdf")
    monkeypatch.setattr(
        "lecturepilot.study.ingest.extract._extract",
        lambda *a: (_ for _ in ()).throw(AssertionError("re-extracted")),
    )
    assert _extract(course, "a.pdf") == first


def test_configured_office_converter_error_is_reported_without_local_retry(course, monkeypatch):
    from lecturepilot.sources.document_converter_client import (
        DocumentConverterClient,
        DocumentConverterUnavailable,
    )

    def unavailable(client, **kwargs):
        assert client.base_url == "http://converter"
        raise DocumentConverterUnavailable()

    monkeypatch.setenv("LECTUREPILOT_DOCUMENT_CONVERTER_URL", "http://converter")
    monkeypatch.setattr(DocumentConverterClient, "convert", unavailable)
    add_file(course[0], course[1], "sheet.docx", b"PK\x03\x04not-really")
    manifest = _extract(course, "sheet.docx")
    assert manifest.status == "failed" and "document-converter" in manifest.error
