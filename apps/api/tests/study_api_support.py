"""Fixtures for study HTTP tests: a seeded knowledge snapshot and fake model seams.

Every private field carries a distinctive `SECRET` marker so leak checks can scan whole
response bodies.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable

from lecturepilot.llm.model_client import ModelExecutionError
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import MaterialsFile, SealState
from lecturepilot.study.ingest.snapshot_store import write_snapshot
from lecturepilot.study.items import Anchor, Item, ItemPrivate, ItemSubpart, McqChoice
from lecturepilot.study.items import RubricCriterion
from lecturepilot.study.knowledge import Concept, KnowledgeSnapshot, Material
from lecturepilot.study_api.grade_jobs import GradeJobs
from lecturepilot.study_api.model_seam import StudyCall, StudyModels, StudyReply

PNG = (  # the smallest complete PNG header: signature, 1x1 IHDR, IEND
    b"\x89PNG\r\n\x1a\n"
    + b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x00\x00\x00\x00:~\x9bU"
    + b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


def digest(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def material(path: str, role: str, sealed: bool = False, pairs: str | None = None) -> Material:
    return Material(
        path=path,
        digest=digest(path),
        kind="pdf",
        role=role,
        role_source="model",
        pairs_with=pairs,
        sealed=sealed,
        page_count=2,
        pages_extracted=2,
        status="ready",
    )


def private(iid: str, criteria=("k1", "k2"), **extra) -> ItemPrivate:
    return ItemPrivate(
        reference=f"SECRET reference solution text for {iid} with enough length",
        criteria=[
            RubricCriterion(id=c, text=f"SECRET criterion {c}", points=1.0) for c in criteria
        ],
        criteria_source="reference",
        worked_solution=f"SECRET worked solution for {iid}: first step then second step",
        **extra,
    )


def _item(iid: str, form: str = "free_response", **extra) -> Item:
    fields = {
        "id": iid,
        "revision": 1,
        "family_id": extra.pop("family", f"fam-{iid}"),
        "concept_ids": extra.pop("concepts", ["c-ft"]),
        "form": form,
        "origin": extra.pop("origin", "exercise_sheet"),
        "est_minutes": 5,
        "stem": extra.pop("stem", f"Stem of {iid}"),
        "anchors": extra.pop("anchors", [Anchor(material_digest=digest("sheet.pdf"), page=1)]),
    }
    return Item(**fields, **extra)


def snapshot(course_id: str, *, sealed: bool = False) -> tuple[KnowledgeSnapshot, MaterialsFile]:
    materials = [
        material("lecture.pdf", "slides"),
        material("sheet.pdf", "exercise_sheet"),
        material("sheet-solution.pdf", "solution", pairs="sheet.pdf"),
    ]
    concepts = [
        Concept(
            id="c-ft",
            title="Fourier transform",
            summary="Transform a signal",
            kind="procedure",
            anchors=[Anchor(material_digest=digest("lecture.pdf"), page=1)],
            exam_weight=2.0,
            weight_basis="past_exam_points",
        ),
        Concept(
            id="c-conv",
            title="Convolution",
            summary="Combine signals",
            kind="concept",
            prerequisites=["c-ft"],
            exam_weight=1.0,
            weight_basis="exercise_frequency",
        ),
    ]
    items = [
        _item("fr-one", family="fam-ft", private=private("fr-one")),
        _item("fr-two", family="fam-ft", private=private("fr-two")),
        _item(
            "mcq-one",
            "mcq",
            choices=[McqChoice(id="A", text="Linear"), McqChoice(id="B", text="Quadratic")],
            private=private(
                "mcq-one",
                criteria=("k1",),
                mcq_key="A",
                option_explanations={"B": "Quadratic terms do not appear."},
            ),
        ),
        _item("num-one", "numeric", private=private("num-one", ("k1",), numeric_answer=2.5)),
        _item(
            "ord-one",
            "ordering",
            concepts=["c-conv"],
            # printed c, a, b; the solution orders them a, b, c
            subparts=[ItemSubpart(label=x, stem=f"Step {x} text") for x in ("c", "a", "b")],
            private=private("ord-one", ("k1",), step_order=["a", "b", "c"]),
        ),
    ]
    if sealed:
        materials += [material("exam-2025.pdf", "past_exam", sealed=True)]
        items.append(
            _item(
                "sealed-one",
                status="sealed",
                origin="past_exam",
                stem="SECRET sealed stem",
                anchors=[Anchor(material_digest=digest("exam-2025.pdf"), page=1)],
                private=private("sealed-one"),
            )
        )
    seal = SealState(decision="auto", sealed_paths=["exam-2025.pdf"] if sealed else [])
    knowledge = KnowledgeSnapshot(
        course_id=course_id, revision="k1", materials=materials, concepts=concepts, items=items
    )
    return knowledge, MaterialsFile(materials=materials, seal=seal)


def seed(client, *, sealed: bool = False, exam_date: str | None = None) -> str:
    body = {"title": "Signals", "language": "en"}
    if exam_date:
        body["exam_date"] = exam_date
    response = client.post("/courses", json=body)
    assert response.is_success, response.text
    course_id = response.json()["id"]
    knowledge, materials = snapshot(course_id, sealed=sealed)
    paths = KnowledgePaths(client.app.state.layout, course_id)
    write_snapshot(paths, knowledge, materials, {}, {})
    for m in materials.materials:
        for page in (1, 2):
            target = paths.page_text(m.digest, page)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"{m.path} page {page} text", encoding="utf-8")
    return course_id


class FakeStructured:
    def __init__(self, handlers: dict[str, Callable[[StudyCall], dict]] | None = None):
        self.handlers = {"study.lesson-review": lambda call: {"problems": []}, **(handlers or {})}
        self.calls: list[StudyCall] = []
        self.rejections: list[str] = []  # validation errors sent back to the "model"

    async def complete(self, call: StudyCall) -> StudyReply:
        self.calls.append(call)
        handler = self.handlers.get(call.stage)
        if handler is None:
            raise RuntimeError(f"no fake handler for {call.stage}")
        output = handler(call)
        for attempt in range(3 if call.validate is not None else 0):
            try:  # like the native path's two retries, with a model repeating its output
                output = call.validate(output)
                break
            except ValueError as error:
                self.rejections.append(str(error))
                if attempt == 2:
                    raise ModelExecutionError(f"{call.stage} returned invalid output") from error
        return StudyReply(output=output, model="fake-model")


class FakeTutor:
    def __init__(self, reply: str = "Try writing the definition first."):
        self.reply = reply
        self.calls = []

    async def stream(self, call):
        self.calls.append(call)
        call.tools.read_page(digest("lecture.pdf"), 1)
        yield {"type": "activity", "tool": "read_page"}
        yield {"type": "delta", "text": self.reply}
        yield {"type": "final", "text": self.reply}


def use_models(client, structured=None, tutor=None) -> StudyModels:
    models = StudyModels(structured=structured or FakeStructured(), tutor=tutor or FakeTutor())
    study = client.app.state.study
    study.models = models
    study.grades = GradeJobs(models)
    return models


def wait_grades(client) -> None:
    client.portal.call(client.app.state.study.grades.wait)


def grade_all(met: bool = True, error: str = "Sign error") -> Callable[[StudyCall], dict]:
    def handler(call: StudyCall) -> dict:
        ids = call.prompt.partition("Judge exactly: ")[2].split("\n")[0].split(", ")
        typed = call.prompt.partition("Typed answer:\n")[2].split("\n\n")[0].strip()
        quote = typed[:40] or None if met else None  # met verdicts cite the learner's work
        photo = "Handwritten answer:" in call.prompt and not quote and met
        region = {"image": 0, "box": None} if photo else None  # or point at the photo
        outcome = "met" if met else "unmet"
        return {
            "verdicts": [
                {"criterion_id": i, "outcome": outcome, "quote": quote, "region": region}
                for i in ids
            ],
            "named_error": None if met else error,
            "error_severity": None if met else "major",
            "correction_hint": None if met else "Fix the sign of the exponent.",
            "uncertain": False,
        }

    return handler
