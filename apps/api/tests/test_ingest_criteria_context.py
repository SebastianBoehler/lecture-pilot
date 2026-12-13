"""Criteria for tasks without a reference see their own source pages and the course title."""

import pytest

from lecturepilot.study.ingest.service import IngestionService

from ingest_course import REFERENCE_MARK, SEALED_EXAM_MARK, fake_model, write_course
from ingest_helpers import make_course


@pytest.fixture
async def requests(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    layout, course_id = make_course(tmp_path)
    write_course(layout, course_id)
    model = fake_model()
    service = IngestionService(layout, lambda: model)
    await service.start_ingestion(course_id)
    await service.wait(course_id)
    return [r for r in model.requests if r.step == "criteria"]


async def test_unreferenced_task_gets_its_page_and_course(requests):
    gaussian = next(r for r in requests if "Gaussian pulse" in r.prompt)
    assert "No reference solution" in gaussian.prompt
    assert "Source pages of this task:" in gaussian.prompt
    assert "=== page 2 ===" in gaussian.prompt
    assert gaussian.context == "Course: Signals"


async def test_referenced_and_sealed_calls_keep_their_inputs(requests):
    sinc = next(r for r in requests if REFERENCE_MARK in r.prompt)
    assert "Source pages" not in sinc.prompt and sinc.context == ""
    for request in requests:
        if SEALED_EXAM_MARK not in request.prompt:
            # Another paper's sealed text never reaches an unrelated task's criteria call.
            assert SEALED_EXAM_MARK not in request.context


async def test_abbreviations_from_slides_reach_criteria_and_tags_but_never_sealed_ones(
    tmp_path, monkeypatch
):
    from ingest_course import FILES

    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    files = dict(FILES)
    files["slides/lecture1.pdf"] = [
        *FILES["slides/lecture1.pdf"],
        "The Fourier Transform (FT) of a pulse.",
    ]
    files["sheets/sheet2.pdf"] = [
        "Exercise 1: Compute the FT of a decaying exponential. (5 points)"
    ]
    files["exams/exam-2023.pdf"] = [
        FILES["exams/exam-2023.pdf"][0],
        f"Exercise 1: Prove the FT shift rule {SEALED_EXAM_MARK}. (10 points)",
        f"Zebra Kernel Transform (ZKT) {SEALED_EXAM_MARK}",
    ]
    layout, course_id = make_course(tmp_path)
    write_course(layout, course_id, files)
    model = fake_model()
    service = IngestionService(layout, lambda: model)
    await service.start_ingestion(course_id)
    await service.wait(course_id)

    criteria = next(r for r in model.requests if r.step == "criteria" and "decaying" in r.prompt)
    assert "FT = Fourier Transform" in criteria.prompt
    tags = [r for r in model.requests if r.step == "tag" and "decaying" in r.prompt]
    assert tags and "FT = Fourier Transform" in tags[0].prompt
    assert not any("ZKT =" in "\n".join(r.texts()) for r in model.requests)
    # The glossary is read from open material, so sealed calls never carry it either.
    sealed = [r for r in model.requests if r.step in ("sealed-criteria", "sealed-tag")]
    assert any("FT shift rule" in r.prompt for r in sealed)
    assert not any("Fourier Transform" in "\n".join(r.texts()) for r in sealed)
