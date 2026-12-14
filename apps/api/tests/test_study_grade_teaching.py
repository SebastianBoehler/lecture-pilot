"""The grader sees how the course teaches the item's topic: the concept's own page and the
teaching page that best matches the task, never an exercise sheet, solution or sealed
paper (whose text is marked here with distinctive strings)."""

import pytest

from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study_api.grade_teaching import bm25, terms

from study_api_support import FakeStructured, digest, grade_all, seed, use_models, wait_grades


def write_page(client, course_id, path, page, text):
    target = KnowledgePaths(client.app.state.layout, course_id).page_text(digest(path), page)
    target.write_text(text, encoding="utf-8")


@pytest.fixture
def study(client):
    course_id = seed(client, sealed=True)
    write_page(client, course_id, "lecture.pdf", 2, "Windowed transforms: stem one criterion.")
    for path in ("sheet.pdf", "sheet-solution.pdf", "exam-2025.pdf"):
        for page in (1, 2):
            write_page(client, course_id, path, page, f"HIDDENPAGE {path} stem one criterion")
    fake = FakeStructured({"study.grade": grade_all(met=False)})
    use_models(client, fake)
    return client, course_id, fake


def test_the_grader_reads_the_teaching_pages_and_nothing_private(study):
    client, course_id, fake = study
    base = f"/courses/{course_id}/study/attempts"
    attempt = client.post(base, json={"item_id": "fr-one"}).json()["attempt_id"]
    form = {"idempotency_key": "k", "markdown": "F"}
    assert client.post(f"{base}/{attempt}/answer", data=form).status_code == 200
    client.post(f"{base}/{attempt}/confidence", json={"confidence": 3})
    assert client.post(f"{base}/{attempt}/reveal").status_code == 200
    wait_grades(client)
    call = next(c for c in fake.calls if c.stage == "study.grade")
    assert "How this course teaches the topic:" in call.context
    assert "[lecture.pdf p.1]\nlecture.pdf page 1 text" in call.context  # the concept's page
    assert "[lecture.pdf p.2]\nWindowed transforms" in call.context  # matches the task
    assert "HIDDENPAGE" not in call.context and call.tier == "grading"


def test_bm25_prefers_rare_task_words_over_common_ones():
    pages = {
        "a": "die Varianz der Stichprobe und die Bessel Korrektur",
        "b": "die die die und und der der Stichprobe",
        "c": "nothing relevant here",
    }
    assert bm25(pages, terms("Bessel Korrektur der Stichprobe")) == ["a", "b"]
