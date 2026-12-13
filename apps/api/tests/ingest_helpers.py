"""Builders for ingestion tests: courses, generated PDFs and a scripted fake model."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.courses.course_store import CourseInput, create_course
from lecturepilot.sources.source_index import refresh_course_source_index
from lecturepilot.study.ingest.model_client import ModelReply, ModelRequest


def make_course(root: Path) -> tuple[StorageLayout, str]:
    layout = StorageLayout(root)
    course = create_course(layout, CourseInput(title="Signals", language="en"))
    return layout, course.id


def add_file(layout: StorageLayout, course_id: str, path: str, content: bytes | str) -> Path:
    target = layout.course_uploads_dir(course_id) / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content.encode() if isinstance(content, str) else content)
    return target


def indexed(layout: StorageLayout, course_id: str):
    return refresh_course_source_index(
        course_id=course_id,
        uploads_dir=layout.course_uploads_dir(course_id),
        index_path=layout.course_source_index_path(course_id),
    ).files


def make_pdf(pages: list[str]) -> bytes:
    import fitz

    document = fitz.open()
    for text in pages:
        page = document.new_page(width=420, height=595)
        page.insert_text((40, 60), text, fontsize=10)
    payload = document.tobytes()
    document.close()
    return payload


def make_png() -> bytes:
    import fitz

    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 20, 10), False)
    pixmap.clear_with(200)
    return pixmap.tobytes("png")


Handler = Callable[[ModelRequest], dict]


class FakeModel:
    """Answers each request with `handlers[step](request)`; records every request."""

    def __init__(self, handlers: dict[str, Handler], *, fail_after: int | None = None) -> None:
        self.handlers = handlers
        self.requests: list[ModelRequest] = []
        self.fail_after = fail_after

    async def complete(self, request: ModelRequest) -> ModelReply:
        if self.fail_after is not None and len(self.requests) >= self.fail_after:
            raise RuntimeError("simulated crash")
        self.requests.append(request)
        output = self.handlers[request.step](request)
        if request.validate is not None:
            output = request.validate(output)
        json.dumps(output)  # outputs must be JSON like a provider's
        return ModelReply(output=output, input_tokens=100, output_tokens=10)

    def steps(self) -> list[str]:
        return [request.step for request in self.requests]

    def all_text(self) -> list[tuple[str, str]]:
        return [(r.step, "\n".join(r.texts())) for r in self.requests]
