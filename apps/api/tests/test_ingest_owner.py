"""Owner overrides rebuild from saved artifacts; item revisions track content changes."""

import pytest

from lecturepilot.study.ingest.service import IngestionService

from ingest_course import fake_model, write_course
from ingest_helpers import make_course


@pytest.fixture
async def ingested(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    layout, course_id = make_course(tmp_path)
    write_course(layout, course_id)
    model = fake_model()
    service = IngestionService(layout, lambda: model)
    await service.start_ingestion(course_id)
    await service.wait(course_id)
    return service, course_id, model


async def test_rename_and_merge_concepts_without_model_calls(ingested):
    service, course_id, model = ingested
    calls = len(model.requests)
    snapshot = await service.knowledge_snapshot(course_id)
    ids = {c.title: c.id for c in snapshot.concepts}
    await service.rename_concept(course_id, ids["Fourier transform"], "Fourier transform (FT)")
    await service.merge_concepts(course_id, ids["Convolution theorem"], ids["Fourier transform"])
    snapshot = await service.knowledge_snapshot(course_id)
    assert [c.title for c in snapshot.concepts] == ["Fourier transform (FT)"]
    assert all(i.concept_ids == [ids["Fourier transform"]] for i in snapshot.items)
    assert len(model.requests) == calls


async def test_not_examined_concepts_get_zero_weight(ingested):
    service, course_id, model = ingested
    calls = len(model.requests)
    concept = (await service.knowledge_snapshot(course_id)).concepts[0]
    await service.set_not_examined(course_id, concept.id, True)
    changed = (await service.knowledge_snapshot(course_id)).concept(concept.id)
    assert changed.exam_weight == 0 and "not_examined" in changed.owner_flags
    await service.set_not_examined(course_id, concept.id, False)
    restored = (await service.knowledge_snapshot(course_id)).concept(concept.id)
    assert restored.exam_weight == concept.exam_weight and not restored.owner_flags
    assert len(model.requests) == calls


async def test_flagged_items_stay_out_of_practice(ingested):
    service, course_id, model = ingested
    snapshot = await service.knowledge_snapshot(course_id)
    item = next(i for i in snapshot.items if i.origin == "exercise_sheet" and i.status == "active")
    status = await service.flag_item(course_id, item.id, "wrong stem")
    assert status.stale
    snapshot = await service.knowledge_snapshot(course_id)
    flagged = snapshot.item(item.id)
    assert flagged.status == "flagged" and flagged.revision == item.revision  # metadata only
    public = await service.public_knowledge(course_id)
    assert item.id in {i.id for i in public.items}  # visible to the owner for review


async def test_a_flag_never_lifts_a_seal(ingested):
    service, course_id, _ = ingested
    snapshot = await service.knowledge_snapshot(course_id)
    sealed = next(i for i in snapshot.items if i.status == "sealed")
    await service.flag_item(course_id, sealed.id, "typo")
    assert (await service.knowledge_snapshot(course_id)).item(sealed.id).status == "sealed"
    public = await service.public_knowledge(course_id)
    assert sealed.id not in {i.id for i in public.items}


async def test_owner_role_change_wins_and_marks_work_stale(ingested):
    service, course_id, model = ingested
    status = await service.set_material_role(course_id, "sheets/sheet1.pdf", "other")
    public = await service.public_knowledge(course_id)
    sheet = next(m.material for m in public.materials if m.material.path == "sheets/sheet1.pdf")
    assert (sheet.role, sheet.role_source, status.stale) == ("other", "owner", True)
    assert not [i for i in public.items if i.origin == "exercise_sheet"]


async def test_new_prompt_version_redoes_only_that_step(ingested, monkeypatch):
    service, course_id, model = ingested
    before = {i.id: i for i in (await service.knowledge_snapshot(course_id)).items}
    from lecturepilot.study.ingest import criteria

    monkeypatch.setattr(criteria, "CRITERIA_PROMPT", "criteria-v-next")
    await service.start_ingestion(course_id)
    status = await service.wait(course_id)
    assert status.steps["criteria"].calls > 0 and status.steps["tasks"].calls == 0
    after = await service.knowledge_snapshot(course_id)
    # Same criteria text from the fake model: content is unchanged, so are revisions.
    assert {i.id: i.revision for i in after.items} == {i: x.revision for i, x in before.items()}
    assert after.revision == (await service.knowledge_snapshot(course_id)).revision


async def test_unknown_course_is_rejected(tmp_path):
    from fastapi import HTTPException

    layout, _ = make_course(tmp_path)
    service = IngestionService(layout, fake_model)
    with pytest.raises(HTTPException):
        await service.start_ingestion("0" * 32)


async def test_a_run_that_builds_nothing_reports_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    from ingest_helpers import add_file

    layout, course_id = make_course(tmp_path)
    add_file(layout, course_id, "slides.docx", b"PK\x03\x04broken")
    model = fake_model()
    service = IngestionService(layout, lambda: model)
    await service.start_ingestion(course_id)
    status = await service.wait(course_id)
    assert status.state == "failed" and "per-file errors" in status.error
    assert "document-converter" in status.files["slides.docx"].error
    assert await service.knowledge_snapshot(course_id) is None


async def test_changed_reference_bumps_revision_and_merges_keep_history(ingested, monkeypatch):
    service, course_id, model = ingested
    before = await service.knowledge_snapshot(course_id)
    sheet_item = next(
        i for i in before.items if i.private.reference and "sinc" in i.private.reference
    )

    def crit(text: str, points: float) -> dict:
        return {"text": text, "points": points, "check": "reasoning", "facet": "explain"} | {
            "required": True
        }

    def new_criteria(request):
        return {"criteria": [crit("Names the sinc spectrum", 4.0)]}

    from lecturepilot.study.ingest import criteria

    monkeypatch.setattr(criteria, "CRITERIA_PROMPT", "criteria-v-next")
    model.handlers["criteria"] = lambda r: (
        new_criteria(r)
        if "sinc" in r.prompt
        else {
            "criteria": [
                crit("x", float(r.prompt.split("Total points: ")[1].split()[0]) / 2),
                crit("y", float(r.prompt.split("Total points: ")[1].split()[0]) / 2),
            ]
        }
    )
    await service.start_ingestion(course_id)
    await service.wait(course_id)
    after = await service.knowledge_snapshot(course_id)
    assert after.item(sheet_item.id).revision == sheet_item.revision + 1
    assert after.item_revision(sheet_item.id, sheet_item.revision) is not None

    ids = {c.title: c.id for c in after.concepts}
    await service.merge_concepts(course_id, ids["Fourier transform"], ids["Convolution theorem"])
    merged = await service.knowledge_snapshot(course_id)
    old = merged.item_revision(sheet_item.id, sheet_item.revision)
    assert old is not None and old.concept_ids == [ids["Convolution theorem"]]
    assert merged.item(sheet_item.id).revision == sheet_item.revision + 1
