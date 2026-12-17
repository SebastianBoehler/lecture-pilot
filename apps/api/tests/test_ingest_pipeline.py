import pytest

from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.service import IngestionService
from lecturepilot.study.ingest.snapshot_store import read_concept_notes

from ingest_course import (
    REFERENCE_MARK,
    SEALED_EXAM_MARK,
    SEALED_SOLUTION_MARK,
    fake_model,
    write_course,
)
from ingest_helpers import make_course


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    layout, course_id = make_course(tmp_path)
    write_course(layout, course_id)
    model = fake_model()
    service = IngestionService(layout, lambda: model)
    return layout, course_id, service, model


async def run(service, course_id):
    await service.start_ingestion(course_id)
    return await service.wait(course_id)


async def test_full_run_builds_a_snapshot(setup):
    layout, course_id, service, model = setup
    status = await run(service, course_id)
    assert status.state == "succeeded", status.error
    snapshot = await service.knowledge_snapshot(course_id)
    titles = sorted(c.title for c in snapshot.concepts)
    assert titles == ["Convolution theorem", "Fourier transform"]
    conv = next(c for c in snapshot.concepts if c.title == "Convolution theorem")
    fourier = next(c for c in snapshot.concepts if c.title == "Fourier transform")
    assert conv.prerequisites == [fourier.id] and fourier.prerequisites == []
    assert fourier.weight_basis == "past_exam_points" and fourier.anchors
    authentic = [i for i in snapshot.items if i.origin != "generated"]
    assert {i.origin for i in authentic} == {"exercise_sheet", "past_exam"}
    sheet1 = [i for i in authentic if i.origin == "exercise_sheet"]
    assert any(REFERENCE_MARK in (i.private.reference or "") for i in sheet1)
    assert all(i.private.criteria_source == "reference" for i in sheet1)
    assert status.steps["role"].calls == 6 and status.steps["tasks"].input_tokens > 0
    notes = read_concept_notes(KnowledgePaths(layout, course_id))
    assert notes["quarantined_edges"][0]["reason"].startswith("would close cycle")


async def test_most_recent_past_exam_is_sealed_and_never_sent(setup):
    layout, course_id, service, model = setup
    await run(service, course_id)
    public = await service.public_knowledge(course_id)
    sealed = {m.material.path for m in public.materials if m.material.sealed}
    assert sealed == {"exams/exam-2023.pdf", "exams/exam-2023-solution.pdf"}
    for step, text in model.all_text():
        if SEALED_EXAM_MARK in text or SEALED_SOLUTION_MARK in text:
            assert step == "role" or step.startswith("sealed-"), f"sealed text reached {step}"
        if step.startswith("sealed-") and step != "sealed-tag":
            assert "CONCEPT:" not in text and "Gaussian" not in text and REFERENCE_MARK not in text
    seal_index = max(n for n, s in enumerate(model.steps()) if s == "role")
    assert all(s == "role" for s in model.steps()[: seal_index + 1])


async def test_sealed_paper_is_extracted_in_isolation_and_kept_sealed(setup):
    _, course_id, service, model = setup
    status = await run(service, course_id)
    assert {"sealed-tasks", "sealed-solutions", "sealed-criteria"} <= set(model.steps())
    assert status.steps["sealed-tasks"].calls == 1
    snapshot = await service.knowledge_snapshot(course_id)
    sealed = [i for i in snapshot.items if i.status == "sealed"]
    assert len(sealed) == 1 and sealed[0].concept_ids
    assert SEALED_SOLUTION_MARK in (sealed[0].private.reference or "")
    public = (await service.public_knowledge(course_id)).model_dump_json()
    assert SEALED_EXAM_MARK not in public and sealed[0].id not in public
    again = await run(service, course_id)
    assert again.steps.get("sealed-tasks") is None or again.steps["sealed-tasks"].calls == 0


async def test_public_outputs_never_carry_private_or_sealed_text(setup):
    layout, course_id, service, _ = setup
    await run(service, course_id)
    outputs = [
        (await service.public_knowledge(course_id)).model_dump_json(),
        (await service.ingestion_status(course_id)).model_dump_json(),
        KnowledgePaths(layout, course_id).report.read_text(),
    ]
    for payload in outputs:
        for secret in (
            REFERENCE_MARK,
            SEALED_EXAM_MARK,
            SEALED_SOLUTION_MARK,
            "GENERATED-REFERENCE",
        ):
            assert secret not in payload
        assert "States the key idea" not in payload and '"private"' not in payload


async def test_items_cover_every_page_of_open_sources(setup):
    _, course_id, service, _ = setup
    await run(service, course_id)
    public = await service.public_knowledge(course_id)
    for entry in public.materials:
        if entry.material.sealed or entry.material.role not in {"exercise_sheet", "past_exam"}:
            continue
        coverage = next(c for c in entry.coverage if c.step == "items")
        assert coverage.complete, entry.material.path


async def test_gap_items_fill_concepts_without_enough_authentic_items(setup):
    _, course_id, service, _ = setup
    await run(service, course_id)
    snapshot = await service.knowledge_snapshot(course_id)
    for concept in snapshot.concepts:
        mine = [i for i in snapshot.items if concept.id in i.concept_ids and i.status == "active"]
        assert len(mine) >= 2 and any(i.applied for i in mine)
    generated = [i for i in snapshot.items if i.origin == "generated"]
    assert generated and all(i.private.criteria_source == "generated" for i in generated)


async def test_generated_criteria_follow_the_course_pages_never_sealed_ones(setup):
    layout, course_id, service, model = setup
    await run(service, course_id)
    snapshot = await service.knowledge_snapshot(course_id)
    exam = next(i for i in snapshot.items if i.origin == "past_exam" and i.status == "active")
    assert exam.private.criteria_source == "generated"
    assert any("as the course defines it" in c.text for c in exam.private.criteria)
    grounded = [r for r in model.requests if r.step == "ground"]
    assert grounded and all("CONCEPT:" in r.context for r in grounded)
    for request in grounded:
        text = "\n".join(request.texts())
        assert SEALED_EXAM_MARK not in text and SEALED_SOLUTION_MARK not in text
        assert REFERENCE_MARK not in text  # tasks with a reference keep their own criteria
