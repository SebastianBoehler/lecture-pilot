import pytest

from lecturepilot.study.ingest.calls import SealedLeak
from lecturepilot.study.ingest.model_client import ModelRequest
from lecturepilot.study.ingest.records import SealState
from lecturepilot.study.ingest.sealing import SealCandidate, decide_seal
from lecturepilot.study.ingest.service import IngestionService

from ingest_course import FILES, SEALED_EXAM_MARK, fake_model, write_course
from ingest_helpers import make_course

NONE = SealState(decision="none")


def exam(path, date=None, role="past_exam", pairs=None):
    return SealCandidate(path, role, pairs, date)


def test_two_exams_seal_the_most_recent_by_date_then_filename_then_order():
    assert decide_seal(
        [exam("a.pdf", "2021"), exam("b.pdf", "2020-02")], NONE, {}
    ).sealed_paths == ["a.pdf"]
    assert decide_seal(
        [exam("klausur-ss23.pdf"), exam("klausur-2022.pdf")], NONE, {}
    ).sealed_paths == ["klausur-ss23.pdf"]
    assert decide_seal([exam("exam-a.pdf"), exam("exam-b.pdf")], NONE, {}).sealed_paths == [
        "exam-b.pdf"
    ]


def test_one_exam_is_quarantined_while_the_decision_is_pending():
    found = [exam("only.pdf"), exam("only-sol.pdf", role="past_exam_solution", pairs="only.pdf")]
    state = decide_seal(found, NONE, {})
    assert state.sealed_paths == ["only-sol.pdf", "only.pdf"] and state.seal_decision_pending
    opened = decide_seal(found, state, {"only.pdf": False})
    assert opened.sealed_paths == [] and opened.decision == "owner"


def test_solutions_are_sealed_with_their_exam_and_decisions_are_stable():
    found = [
        exam("e1.pdf", "2020"),
        exam("e2.pdf", "2021"),
        exam("e2-sol.pdf", role="past_exam_solution", pairs="e2.pdf"),
    ]
    first = decide_seal(found, NONE, {})
    assert first.sealed_paths == ["e2-sol.pdf", "e2.pdf"] and first.decision == "auto"
    later = decide_seal([*found, exam("e3.pdf", "2022")], first, {})
    assert later.sealed_paths == first.sealed_paths


def test_owner_choice_wins():
    found = [exam("e1.pdf", "2020"), exam("e2.pdf", "2021")]
    state = decide_seal(found, NONE, {"e2.pdf": False, "e1.pdf": True})
    assert state.sealed_paths == ["e1.pdf"] and state.decision == "owner"


def test_guard_refuses_requests_with_sealed_lines(tmp_path, monkeypatch):
    from lecturepilot.study.ingest.paths import KnowledgePaths
    from lecturepilot.study.ingest.records import PageManifest
    from lecturepilot.study.ingest.seal_guard import SealGuard

    paths = KnowledgePaths(make_course(tmp_path)[0], make_course(tmp_path)[1])
    manifests = []
    for digest, text in (
        ("a" * 64, f"Shared exam header line text\nTask 1 {SEALED_EXAM_MARK} prove it"),
        ("b" * 64, "Shared exam header line text\nOpen task"),
    ):
        paths.pages(digest).mkdir(parents=True)
        paths.page_text(digest, 1).write_text(text)
        manifests.append(
            PageManifest(
                extractor_version="x",
                path=digest,
                digest=digest,
                kind="pdf",
                page_count=1,
                pages_extracted=1,
                images=False,
                status="ready",
            )
        )
    guard = SealGuard(paths, [manifests[0]], [manifests[1]])

    def request(prompt):
        return ModelRequest(step="tasks", instructions="", context="", prompt=prompt, schema={})

    guard(request("Shared exam header line text"))  # boilerplate shared with open files passes
    with pytest.raises(SealedLeak):
        guard(request(f"x Task 1 {SEALED_EXAM_MARK} prove it y"))


@pytest.fixture
def single_exam(tmp_path, monkeypatch):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    layout, course_id = make_course(tmp_path)
    files = {k: v for k, v in FILES.items() if "2023" not in k}
    write_course(layout, course_id, files)
    model = fake_model()
    return IngestionService(layout, lambda: model), course_id, model


async def test_single_exam_is_quarantined_then_owner_seal_keeps_it_hidden_without_calls(
    single_exam,
):
    service, course_id, model = single_exam
    await service.start_ingestion(course_id)
    status = await service.wait(course_id)
    assert status.seal_decision_pending
    public = await service.public_knowledge(course_id)
    assert not [i for i in public.items if i.origin == "past_exam"]  # quarantined meanwhile
    assert public.seal_decision_pending
    calls = len(model.requests)

    status = await service.set_seal(course_id, "exams/exam-2022.pdf", True)
    assert len(model.requests) == calls and not status.seal_decision_pending and status.stale
    public = await service.public_knowledge(course_id)
    assert not [i for i in public.items if i.origin == "past_exam"]
    snapshot = await service.knowledge_snapshot(course_id)
    assert {i.status for i in snapshot.items if i.origin == "past_exam"} == {"sealed"}

    await service.start_ingestion(course_id)
    await service.wait(course_id)
    for step, text in model.all_text()[calls:]:
        assert "Gaussian pulse" not in text, step


async def test_sealed_items_never_shape_exam_weights(tmp_path, monkeypatch):
    """Weights (and so planner priority) come from open material only: retagging or re-pointing
    the sealed paper leaves every concept weight unchanged."""
    import re

    from ingest_course import tag, tasks

    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")

    async def weights(name: str, model) -> dict:
        layout, course_id = make_course(tmp_path / name)
        write_course(layout, course_id)
        service = IngestionService(layout, lambda: model)
        await service.start_ingestion(course_id)
        await service.wait(course_id)
        snapshot = await service.knowledge_snapshot(course_id)
        assert any(i.status == "sealed" for i in snapshot.items)
        return {c.title: (c.exam_weight, c.weight_basis) for c in snapshot.concepts}

    def every_concept(request):
        if "Criteria:" in request.prompt:
            return {
                "concept_ids": [None] * len(request.prompt.split("Criteria:\n")[1].splitlines())
            }
        result = tag(request)
        ids = sorted({c for row in result["tags"] for c in row["concept_ids"]})
        ids += re.findall(r"- (c-[\w-]+):", request.context)
        return {"tags": [{**row, "concept_ids": sorted(set(ids))[:3]} for row in result["tags"]]}

    def heavy(request):
        result = tasks(request)
        return {**result, "tasks": [{**t, "points": 90.0} for t in result["tasks"]]}

    skewed = fake_model()
    skewed.handlers["sealed-tag"] = every_concept
    skewed.handlers["sealed-tasks"] = heavy
    assert await weights("plain", fake_model()) == await weights("skewed", skewed)


async def test_offline_edit_keeps_committed_multitopic_rubric(tmp_path, monkeypatch):
    import re

    from ingest_course import tag
    from lecturepilot.study.ingest.artifacts import ArtifactStore

    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    layout, course_id = make_course(tmp_path)
    write_course(layout, course_id)
    model = fake_model()

    def tag_two(request):
        if "Criteria:" in request.prompt:
            return {"concept_ids": re.findall(r"^(c-[\w-]+):", request.context, re.M)[:2]}
        ids = re.findall(r"- (c-[\w-]+):", request.context)[:2]
        return {"tags": [{**row, "concept_ids": ids} for row in tag(request)["tags"]]}

    model.handlers["sealed-tag"] = tag_two
    service = IngestionService(layout, lambda: model)
    await service.start_ingestion(course_id)
    await service.wait(course_id)
    snapshot = await service.knowledge_snapshot(course_id)
    paper = next(i for i in snapshot.items if i.status == "sealed")
    assert len(paper.concept_ids) == 2
    assert {c.concept_id for c in paper.private.criteria} == set(paper.concept_ids)

    # Simulate a workspace that has the rubric but no separate mapping artifact.
    get = ArtifactStore.get

    def without_mapping(store, step, key):
        row = get(store, step, key)
        if row and "concept_ids" in row.get("output", {}):
            return None
        return row

    monkeypatch.setattr(ArtifactStore, "get", without_mapping)
    await service.rename_concept(course_id, paper.concept_ids[0], "New title")
    updated = await service.knowledge_snapshot(course_id)
    assert updated.item(paper.id) == paper
