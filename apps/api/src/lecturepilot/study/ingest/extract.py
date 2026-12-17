"""Step 1: full per-page extraction of every uploaded file into `knowledge/pages/<digest>/`.

Runs in a worker thread. Never samples: a file is `ready` only when every page was written.
Office uses the configured converter service or the bounded local MarkItDown worker.
"""

from __future__ import annotations

from functools import partial
import hashlib
import os
from pathlib import Path
import re

from lecturepilot.core.durable_files import atomic_write_json, atomic_write_text
from lecturepilot.sources.bounded_processing import BoundedProcessingError, run_bounded
from lecturepilot.sources.document_converter_client import (
    DocumentConverterClient,
    DocumentConverterError,
)
from lecturepilot.sources.latex_compilation_client import LatexCompilationError, compile_latex_deck
from lecturepilot.sources.local_office import LocalOfficeConverter
from lecturepilot.sources.source_index_models import IndexedSourceFile
from lecturepilot.study.ingest.page_store import read_manifest, write_page_image
from lecturepilot.study.ingest.pages_render import PAGE_BATCH, document_page_count, render_pages
from lecturepilot.study.ingest.pages_text import normalized_pages, notebook_text, text_pages
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import PageManifest

EXTRACTOR_VERSION = "pages-v1"
TEXT_KINDS = {"markdown", "text", "code", "table", "json"}
RENDER_KINDS = {"pdf", "image", "svg"}
OFFICE_KINDS = {"document", "presentation", "spreadsheet"}
DEPENDENCY_KINDS = {"latex-support"}
_DOCUMENTCLASS = re.compile(r"^[^%\n]*\\documentclass", re.MULTILINE)


class SourceChanged(RuntimeError):
    pass


def is_material(file: IndexedSourceFile, files: list[IndexedSourceFile], uploads) -> bool:
    """Support files and included TeX fragments are inputs of other documents, not materials."""
    if file.kind in DEPENDENCY_KINDS:
        return False
    if file.kind != "latex":
        return True
    mains = [f for f in files if f.kind == "latex" and _is_main_tex(uploads / f.path)]
    return not mains or _is_main_tex(uploads / file.path)


def extract_file(
    paths: KnowledgePaths, file: IndexedSourceFile, files: list[IndexedSourceFile]
) -> PageManifest:
    existing = read_manifest(paths, file.sha256)
    if existing and existing.extractor_version == EXTRACTOR_VERSION and existing.complete:
        return existing
    source = paths.uploads / file.path
    try:
        _verify(source, file.sha256)
        manifest = _extract(paths, file, files, source)
        _verify(source, file.sha256)
    except SourceChanged:
        raise
    except (LatexCompilationError, DocumentConverterError, ValueError, OSError) as exc:
        manifest = _failed(file, str(exc) or type(exc).__name__)
    except Exception as exc:  # bounded worker errors and parser crashes stay per-file
        manifest = _failed(file, f"Extraction failed safely: {type(exc).__name__}.")
    atomic_write_json(paths.page_manifest(file.sha256), manifest.model_dump(mode="json"))
    return manifest


def _extract(paths, file, files, source) -> PageManifest:
    if file.kind in RENDER_KINDS:
        return _render(paths, file, str(source))
    if file.kind == "latex" and _is_main_tex(source):
        pdf = compile_latex_deck(
            source_root=paths.uploads,
            inputs=list(files),
            source_path=file.path,
            output_root=paths.compiled,
            lecture_id=file.sha256[:32],
        )
        return _render(paths, file, str(pdf))
    if file.kind in TEXT_KINDS or file.kind == "latex":
        return _write_text_pages(paths, file, text_pages(_read_text(source)))
    if file.kind == "notebook":
        return _write_text_pages(paths, file, text_pages(notebook_text(_read_text(source))))
    if file.kind in OFFICE_KINDS:
        return _office(paths, file, source)
    raise ValueError(
        f"{file.kind} files are not extracted. Upload slides, a PDF or a transcript instead."
    )


def _render(paths: KnowledgePaths, file, pdf_path: str) -> PageManifest:
    total = run_bounded(document_page_count, pdf_path)
    written = 0
    for start in range(0, total, PAGE_BATCH):
        for offset, (text, png) in enumerate(
            run_bounded(render_pages, pdf_path, start, start + PAGE_BATCH)
        ):
            page = start + offset + 1
            atomic_write_text(paths.page_text(file.sha256, page), text)
            write_page_image(paths, file.sha256, page, png)
            written += 1
    return _manifest(file, total, written, images=True)


def _write_text_pages(paths: KnowledgePaths, file, pages: list[str]) -> PageManifest:
    for number, text in enumerate(pages, start=1):
        atomic_write_text(paths.page_text(file.sha256, number), text)
    return _manifest(file, len(pages), len(pages), images=False)


def _office(paths: KnowledgePaths, file: IndexedSourceFile, source: Path) -> PageManifest:
    url = os.getenv("LECTUREPILOT_DOCUMENT_CONVERTER_URL", "").strip()
    client = DocumentConverterClient(url) if url else LocalOfficeConverter()
    root = paths.layout.course_normalized_dir(paths.course_id)
    convert = partial(
        client.convert, path=source, source_path=file.path, sha256=file.sha256, normalized_root=root
    )
    try:
        document = convert() if url else run_bounded(convert)
    except BoundedProcessingError as exc:
        if isinstance(exc.__cause__, DocumentConverterError):
            raise exc.__cause__ from None
        raise DocumentConverterError(str(exc)) from exc
    rendered = root / file.sha256 / "rendered.pdf"
    if file.kind == "presentation" and rendered.is_file() and not rendered.is_symlink():
        return _render(paths, file, str(rendered))
    manifest = _write_text_pages(paths, file, normalized_pages(document))
    manifest.warnings = document.warnings
    return manifest


def _manifest(file, total: int, written: int, *, images: bool) -> PageManifest:
    status = "ready" if written == total else "failed"
    return PageManifest(
        extractor_version=EXTRACTOR_VERSION,
        path=file.path,
        digest=file.sha256,
        kind=file.kind,
        page_count=total,
        pages_extracted=written,
        images=images,
        status=status,
        error=None if status == "ready" else f"Only {written} of {total} pages were extracted.",
    )


def _failed(file, error: str) -> PageManifest:
    return PageManifest(
        extractor_version=EXTRACTOR_VERSION,
        path=file.path,
        digest=file.sha256,
        kind=file.kind,
        page_count=0,
        pages_extracted=0,
        images=False,
        status="failed",
        error=error[:500],
    )


def _verify(path, digest: str) -> None:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            hasher.update(chunk)
    if hasher.hexdigest() != digest:
        raise SourceChanged(f"{path.name} changed during ingestion; it is retried on the next run.")


def _read_text(path) -> str:
    return path.read_bytes().decode("utf-8", errors="replace")


def _is_main_tex(path) -> bool:
    try:
        return bool(_DOCUMENTCLASS.search(_read_text(path)))
    except OSError:
        return False
