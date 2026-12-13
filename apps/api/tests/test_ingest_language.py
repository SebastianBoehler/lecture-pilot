"""Generated concept and item text follows the course language, not each document's."""

import pytest

from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.courses.course_store import CourseInput, CoursePatch, create_course, update_course
from lecturepilot.study.ingest.service import IngestionService

from ingest_course import fake_model, write_course

WRITES_TEXT = {"candidates", "merge", "gaps", "gap-repair"}


async def build(root, language):
    layout = StorageLayout(root)
    course = create_course(layout, CourseInput(title="Signale", language=language))
    write_course(layout, course.id)
    model = fake_model()
    service = IngestionService(layout, lambda: model)
    await service.start_ingestion(course.id)
    status = await service.wait(course.id)
    assert status.state == "succeeded", status.error
    return model


@pytest.mark.parametrize(("language", "name"), [("de", "German"), ("en", "English")])
async def test_text_writing_calls_name_the_course_language(tmp_path, monkeypatch, language, name):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    model = await build(tmp_path, language)
    writing = [r for r in model.requests if r.step in WRITES_TEXT]
    assert {r.step for r in writing} >= {"candidates", "merge", "gaps"}
    for request in writing:
        assert f"Course language: {name}." in "\n".join(request.texts()), request.step


async def test_changing_the_course_language_rewrites_concepts(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    layout = StorageLayout(tmp_path)
    course = create_course(layout, CourseInput(title="Signals", language="en"))
    write_course(layout, course.id)
    service = IngestionService(layout, lambda: fake_model())
    await service.start_ingestion(course.id)
    assert (await service.wait(course.id)).state == "succeeded"

    update_course(layout, course.id, CoursePatch(language="de"))
    again = fake_model()
    service = IngestionService(layout, lambda: again)
    await service.start_ingestion(course.id)
    assert (await service.wait(course.id)).state == "succeeded"
    assert {"candidates", "merge"} <= set(again.steps())
    titles = {c.title for c in (await service.knowledge_snapshot(course.id)).concepts}
    assert titles  # concepts were rebuilt from the new-language state
    assert "tasks" not in again.steps()  # verbatim task extraction does not depend on it
