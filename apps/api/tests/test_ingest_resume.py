"""Resumability and incremental ingestion: re-runs only do missing work."""

import re
import shutil

import pytest

from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.service import IngestionService

from ingest_course import SHEET2, fake_model, write_course
from ingest_helpers import add_file, make_course, make_pdf


@pytest.fixture
def course(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    layout, course_id = make_course(tmp_path)
    write_course(layout, course_id)
    return layout, course_id


async def ingest(layout, course_id, model):
    service = IngestionService(layout, lambda: model)
    await service.start_ingestion(course_id)
    return service, await service.wait(course_id)


def fingerprints(model):
    return [(r.step, r.prompt, r.context) for r in model.requests]


@pytest.mark.parametrize("fraction", [0.1, 0.5, 0.9])
async def test_crash_then_rerun_does_only_missing_work(course, fraction):
    reference = fake_model()
    await ingest(*course, reference)
    total = len(reference.requests)

    layout, course_id = make_course(course[0].root.parent / "second")
    write_course(layout, course_id)
    crash_after = max(1, int(total * fraction))
    crashed = fake_model(fail_after=crash_after)
    _, status = await ingest(layout, course_id, crashed)
    assert status.state == "failed" and "simulated crash" in status.error
    resumed = fake_model()
    _, status = await ingest(layout, course_id, resumed)
    assert status.state == "succeeded", status.error
    assert len(resumed.requests) == total - crash_after
    assert not set(fingerprints(resumed)) & set(fingerprints(crashed))

    again = fake_model()
    _, status = await ingest(layout, course_id, again)
    assert again.requests == [] and status.steps["tasks"].cached > 0


async def test_adding_a_sheet_runs_only_affected_steps(course):
    layout, course_id = course
    service, _ = await ingest(layout, course_id, fake_model())
    before = await service.knowledge_snapshot(course_id)
    add_file(layout, course_id, "sheets/sheet2.pdf", make_pdf(SHEET2))
    model = fake_model()
    _, status = await ingest(layout, course_id, model)
    assert status.state == "succeeded", status.error
    assert sorted(set(model.steps())) == ["criteria", "ground", "role", "tag", "tasks"]
    assert model.steps().count("ground") == 1  # only the new task is grounded
    assert model.steps().count("role") == 1 and model.steps().count("tasks") == 1
    after = await service.knowledge_snapshot(course_id)
    assert after.revision != before.revision
    assert {c.id for c in after.concepts} == {c.id for c in before.concepts}
    authentic = [i for i in after.items if i.origin != "generated"]
    assert len(authentic) == len([i for i in before.items if i.origin != "generated"]) + 1
    # the new authentic item retires a generated one of its concept; none is regenerated
    assert {i.id for i in after.items if i.origin == "generated"} < {
        i.id for i in before.items if i.origin == "generated"
    }


async def test_new_teaching_material_merges_incrementally_with_stable_ids(course):
    layout, course_id = course
    service, _ = await ingest(layout, course_id, fake_model())
    before = {c.title: c.id for c in (await service.knowledge_snapshot(course_id)).concepts}
    add_file(
        layout,
        course_id,
        "slides/lecture2.pdf",
        make_pdf(
            [
                "CONCEPT: Sampling theorem. A band-limited signal is fixed by samples above 2B.",
                "CONCEPT: Fourier transform. The Fourier transform of a sum is the sum of transforms.",
            ]
        ),
    )
    model = fake_model()
    _, status = await ingest(layout, course_id, model)
    assert status.state == "succeeded", status.error
    merges = [r for r in model.requests if r.step == "merge"]
    assert len(merges) == 1 and before["Fourier transform"] in merges[0].context
    assert "Convolution in time" not in merges[0].prompt  # old candidates are not re-sent
    after = {c.title: c.id for c in (await service.knowledge_snapshot(course_id)).concepts}
    assert {k: after[k] for k in before} == before and "Sampling theorem" in after
    assert model.steps().count("candidates") == 1


async def test_failed_role_classification_blocks_every_later_call(course):
    layout, course_id = course
    model = fake_model()

    def broken(request):
        raise ValueError("unparseable")

    model.handlers["role"] = broken
    _, status = await ingest(layout, course_id, model)
    assert status.state == "failed" and "sealing cannot be decided" in status.error
    assert set(model.steps()) == {"role"}


async def test_a_failed_candidate_window_keeps_existing_concepts(course):
    layout, course_id = course
    service, _ = await ingest(layout, course_id, fake_model())
    before = {c.id for c in (await service.knowledge_snapshot(course_id)).concepts}
    from lecturepilot.study.ingest import candidates

    original = candidates.CANDIDATE_PROMPT
    candidates.CANDIDATE_PROMPT = original + "-changed"  # forces new candidate calls
    try:
        model = fake_model()

        def broken(request):
            raise ValueError("provider hiccup")

        model.handlers["candidates"] = broken
        _, status = await ingest(layout, course_id, model)
    finally:
        candidates.CANDIDATE_PROMPT = original
    assert status.steps["candidates"].errors and "merge" not in model.steps()
    after = await service.knowledge_snapshot(course_id)
    assert {c.id for c in after.concepts} == before


async def test_a_cancelled_call_still_saves_its_paid_result(tmp_path):
    """A sibling failure cancels in-flight calls; a reply already paid for is saved first."""
    import asyncio
    import threading
    import time

    from lecturepilot.study.ingest.artifacts import ArtifactStore
    from lecturepilot.study.ingest.calls import StepRunner
    from lecturepilot.study.ingest.model_client import ModelRequest

    class SlowStore(ArtifactStore):
        def __init__(self) -> None:
            self.saved: dict[str, dict] = {}
            self.started = threading.Event()

        def get(self, step, key):
            return None

        def put(self, step, key, value):
            self.started.set()
            time.sleep(0.2)
            self.saved[key] = value
            return value

    store = SlowStore()
    runner = StepRunner(fake_model(), store, {})
    request = ModelRequest(
        step="role", instructions="", context="", prompt="File path: x.pdf", schema={}
    )
    task = asyncio.create_task(runner.call(request, "k1"))
    await asyncio.to_thread(store.started.wait, 5)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert "k1" in store.saved


async def test_material_changed_during_a_build_leaves_knowledge_stale(course):
    layout, course_id = course
    model = fake_model()
    tag = model.handlers["tag"]

    def tag_then_upload(request):
        add_file(layout, course_id, "late/notes.md", "# Added while building")
        return tag(request)

    model.handlers["tag"] = tag_then_upload
    _, status = await ingest(layout, course_id, model)
    assert status.state == "succeeded", status.error
    assert status.stale is True
    _, status = await ingest(layout, course_id, fake_model())
    assert status.state == "succeeded" and status.stale is False


async def test_a_rejected_tag_batch_is_retried_item_by_item(course):
    layout, course_id = course
    reference = fake_model()
    service, _ = await ingest(layout, course_id, reference)
    expected = len((await service.knowledge_snapshot(course_id)).items)
    assert expected

    second, second_id = make_course(course[0].root.parent / "batch")
    write_course(second, second_id)
    model = fake_model()
    tag = model.handlers["tag"]

    def only_single_tasks(request):
        if request.prompt.count("[it-") > 1:
            raise ValueError("tag every listed task ref exactly once")
        return tag(request)

    model.handlers["tag"] = only_single_tasks
    service, status = await ingest(second, second_id, model)
    assert status.state == "succeeded", status.error
    assert not status.steps["tag"].errors
    items = (await service.knowledge_snapshot(second_id)).items
    assert len(items) == expected and all(item.concept_ids for item in items)


async def test_unlisted_and_extra_concept_ids_are_dropped_not_retried(course):
    layout, course_id = course
    model = fake_model()
    tag = model.handlers["tag"]

    def noisy(request):
        output = tag(request)
        for entry in output["tags"]:
            entry["concept_ids"] = ["c-invented", *entry["concept_ids"], *entry["concept_ids"]]
        return output

    model.handlers["tag"] = noisy
    service, status = await ingest(layout, course_id, model)
    assert status.state == "succeeded", status.error
    assert not status.steps["tag"].errors
    for item in (await service.knowledge_snapshot(course_id)).items:
        assert item.concept_ids and "c-invented" not in item.concept_ids
        assert len(item.concept_ids) <= 3


async def test_one_untaggable_task_keeps_its_neighbours_tags(course):
    layout, course_id = course
    first = fake_model()
    service, _ = await ingest(layout, course_id, first)
    reference = {item.id for item in (await service.knowledge_snapshot(course_id)).items}
    tagged = [r.prompt for r in first.requests if r.step == "tag"]
    victim = min(re.findall(r"\[(it-[0-9a-f]+)\]", tagged[0]))
    for step in ("tag", "tag-batch"):  # the tag step runs again; every other step is cached
        shutil.rmtree(
            KnowledgePaths(layout, course_id).ingest_dir / "artifacts" / step, ignore_errors=True
        )
    model = fake_model()
    tag = model.handlers["tag"]

    def refuse_victim(request):
        if f"[{victim}]" in request.prompt:
            raise ValueError("give 1-3 listed concept ids")
        return tag(request)

    model.handlers["tag"] = refuse_victim
    service, status = await ingest(layout, course_id, model)
    assert status.steps["tag"].errors  # the failure is reported, not hidden
    kept = {item.id for item in (await service.knowledge_snapshot(course_id)).items}
    authentic = {i for i in reference if not i.startswith("it-g-")}  # gap filling may add one
    assert {i for i in kept if not i.startswith("it-g-")} == authentic - {victim}
