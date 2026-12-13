"""Create a synthetic demo workspace for screenshots, without any model or provider call.

Usage: python scripts/demo_course.py <workspace-root>   (the directory must be new or empty)

Builds one invented course ("Signals and Systems", exam nine days from today) with its
uploads, extracted pages, materials, concept graph, item bank, subject areas, a few lessons,
topic posters and a short learner history, all through the app's own models and writers.
Grades in the history come from the app's answer-key checks; the one free-text grade is a
hand-written rubric grade recorded under the model name `demo-fixture`.
"""

from __future__ import annotations

import hashlib
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from lecturepilot.core.durable_files import atomic_write_text
from lecturepilot.core.local_owner import LocalContext
from lecturepilot.core.local_workspace import initialize_workspace
from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.courses.course_store import CourseInput, create_course
from lecturepilot.sources.source_index import refresh_course_source_index
from lecturepilot.study.ingest.extract import EXTRACTOR_VERSION
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.prompts import PROMPT_VERSIONS
from lecturepilot.study.ingest.records import FileStatus, IngestStatus, MaterialsFile
from lecturepilot.study.ingest.records import PageManifest, SealState
from lecturepilot.study.ingest.snapshot_store import write_snapshot
from lecturepilot.study.ingest.status_store import write_status
from lecturepilot.study.items import Anchor, Item, ItemPrivate, ItemSubpart, McqChoice
from lecturepilot.study.items import RubricCriterion
from lecturepilot.study.knowledge import Concept, KnowledgeSnapshot, Material
from lecturepilot.study_api.area_content import area_id
from lecturepilot.study_api.area_store import AREAS_FORMAT, inputs_key
from lecturepilot.study_api.job_records import new_generation, write_record
from lecturepilot.study_api.settings import StudySettings, host_timezone, write_settings
from lecturepilot.study_api.store import StudyStore, write_json

import demo_course_content as content
from demo_course_history import DEMO_MODEL, record_history, write_lessons, write_posters
from demo_course_items import ITEMS

REVISION = "demo-1"
SEALED = {"past_exam"}


def criterion_id(text: str) -> str:
    return "k-" + hashlib.sha256(text.encode()).hexdigest()[:10]


def build_item(
    spec: dict, digests: dict[str, str], concepts: dict[str, Concept]
) -> Item:
    sheet = spec["sheet"]
    origin = (
        "generated" if sheet == 0 else "past_exam" if sheet == 4 else "exercise_sheet"
    )
    if sheet:
        anchors = [
            Anchor(material_digest=digests[content.SHEETS[sheet - 1][0]], page=1)
        ]
    else:
        anchors = concepts[spec["concepts"][0]].anchors[:1]
    criteria = [
        RubricCriterion(
            id=criterion_id(text), text=text, points=1.0, check=check, facet=facet
        )
        for text, facet, check in spec["criteria"]
    ]
    reference = spec.get("reference") or _key_text(spec)
    private = ItemPrivate(
        reference=reference,
        criteria=criteria,
        criteria_source="generated" if origin == "generated" else "reference",
        worked_solution=reference if origin != "generated" else None,
        mcq_key=spec.get("key"),
        option_explanations=spec.get("explanations"),
        numeric_answer=spec.get("numeric"),
        tolerance=spec.get("tolerance"),
        step_order=spec.get("order"),
    )
    return Item(
        id=spec["id"],
        revision=1,
        family_id=f"fam-{spec['id']}",
        concept_ids=spec["concepts"],
        form=spec["form"],
        origin=origin,
        points=spec.get("points"),
        est_minutes=spec["est"],
        stem=spec["stem"],
        subparts=[
            ItemSubpart(label=label, stem=stem)
            for label, stem in spec.get("subparts", [])
        ],
        choices=[McqChoice(id=cid, text=text) for cid, text in spec.get("choices", [])],
        anchors=anchors,
        private=private,
        status="sealed" if origin == "past_exam" else "active",
    )


def _key_text(spec: dict) -> str:
    if spec["form"] == "mcq":
        choice = dict(spec["choices"])[spec["key"]]
        return f"Correct option {spec['key']}: {choice}. {spec['criteria'][0][0]}."
    if spec["form"] == "ordering":
        return (
            "Order: " + ", ".join(spec["order"]) + ". " + spec["criteria"][0][0] + "."
        )
    return f"{spec['criteria'][0][0]}."


def sheet_pages() -> dict[str, tuple[str, str | None, list[str]]]:
    """Exercise sheets, their solutions and the past exam, written from the items."""
    out: dict[str, tuple[str, str | None, list[str]]] = {}
    for number, (path, role, title) in enumerate(content.SHEETS, start=1):
        specs = [s for s in ITEMS if s["sheet"] == number]
        tasks, answers = [title], [f"Solutions: {title}"]
        for n, spec in enumerate(specs, start=1):
            task = f"Problem {n}. {spec['stem']}"
            task += "".join(
                f"\n({label}) {text}" for label, text in spec.get("choices", [])
            )
            task += "".join(
                f"\n({label}) {text}" for label, text in spec.get("subparts", [])
            )
            tasks.append(task)
            answers.append(f"Problem {n}. {spec.get('reference') or _key_text(spec)}")
        solution = path.replace(".md", "-solutions.md")
        out[path] = (role, None, ["\n\n".join(tasks)])
        out[solution] = (content.SOLUTION_ROLE[role], path, ["\n\n".join(answers)])
    return out


def write_knowledge(layout: StorageLayout, course_id: str) -> KnowledgeSnapshot:
    paths = KnowledgePaths(layout, course_id)
    files = {
        path: (role, None, pages) for path, role, pages in content.NOTES
    } | sheet_pages()
    for path, (_, _, pages) in files.items():
        atomic_write_text(paths.uploads / path, "\n\n---\n\n".join(pages) + "\n")
    index = refresh_course_source_index(
        course_id=course_id,
        uploads_dir=paths.uploads,
        index_path=layout.course_source_index_path(course_id),
    )
    indexed = {f.path: f for f in index.files}
    digests = {path: f.sha256 for path, f in indexed.items()}
    sealed = {p for p, (role, pair, _) in files.items() if role in SEALED or files.get(pair or "", ("",))[0] in SEALED}  # fmt: skip
    materials, status_files = [], {}
    for path, (role, pair, pages) in files.items():
        digest, kind = digests[path], indexed[path].kind
        for page, text in enumerate(pages, start=1):
            atomic_write_text(paths.page_text(digest, page), text + "\n")
        count = len(pages)
        manifest = PageManifest(extractor_version=EXTRACTOR_VERSION, path=path, digest=digest,
                                kind=kind, page_count=count, pages_extracted=count,
                                images=False, status="ready")  # fmt: skip
        write_json(paths.page_manifest(digest), manifest.model_dump(mode="json"))
        materials.append(Material(path=path, digest=digest, kind=kind, role=role,
                                  role_source="model", pairs_with=pair, sealed=path in sealed,
                                  page_count=count, pages_extracted=count, status="ready"))  # fmt: skip
        status_files[path] = FileStatus(path=path, digest=digest, kind=kind,
                                        steps={"extract": "done"}, page_count=count,
                                        pages_extracted=count)  # fmt: skip
    concepts = {
        cid: Concept(
            id=cid,
            title=title,
            summary=summary,
            kind=kind,
            anchors=[Anchor(material_digest=digests[p], page=n) for p, n in anchors],
            prerequisites=prereqs,
            confusable_with=confusable,
            exam_weight=weight,
            weight_basis=basis,
        )  # fmt: skip
        for cid, title, summary, kind, anchors, prereqs, confusable, weight, basis in content.CONCEPTS
    }
    items = [build_item(spec, digests, concepts) for spec in ITEMS]
    snapshot = KnowledgeSnapshot(course_id=course_id, revision=REVISION, materials=materials,
                                 concepts=list(concepts.values()), items=items)  # fmt: skip
    seal = SealState(decision="auto", sealed_paths=sorted(sealed),
                     reason="The only past exam is reserved for one practice exam.")  # fmt: skip
    write_snapshot(
        paths,
        snapshot,
        MaterialsFile(materials=materials, seal=seal),
        {},
        PROMPT_VERSIONS,
    )
    finished = datetime.now(UTC) - timedelta(days=7)
    write_status(paths, IngestStatus(course_id=course_id, state="succeeded", job_id="demo",
                                     started_at=(finished - timedelta(minutes=9)).isoformat(),
                                     finished_at=finished.isoformat(), revision=REVISION,
                                     files=status_files))  # fmt: skip
    return snapshot


def write_areas(store: StudyStore, course_id: str, snapshot: KnowledgeSnapshot) -> None:
    paths = store.paths(course_id)
    areas = [
        {
            "id": area_id(title),
            "title": title,
            "title_source": "model",
            "concept_ids": members,
        }
        for title, members in content.AREAS
    ]
    record = {"status": "ready", "format": AREAS_FORMAT, "language": content.LANGUAGE,
              "generation": new_generation(), "inputs_key": inputs_key(snapshot.concepts, content.LANGUAGE),
              "generated_at": datetime.now(UTC).isoformat(), "model": DEMO_MODEL, "error": None,
              "areas": areas, "moves": {}}  # fmt: skip
    write_record(paths.areas, record, paths.course_root)


def build(root: Path, now: datetime | None = None) -> str:
    """Write the demo workspace under `root` and return the course id."""
    if root.exists() and (not root.is_dir() or any(root.iterdir())):
        raise SystemExit(f"{root} exists and is not empty; choose a new directory.")
    root.mkdir(parents=True, exist_ok=True)
    initialize_workspace(root.resolve())  # the marker the server checks at startup
    layout = StorageLayout(root.resolve())
    now = now or datetime.now(UTC)
    zone = host_timezone()
    write_settings(
        layout, StudySettings(daily_minutes=content.DAILY_MINUTES, timezone=zone)
    )
    today: date = now.astimezone(ZoneInfo(zone)).date()
    course = create_course(layout, CourseInput(
        title=content.TITLE, language=content.LANGUAGE, exam_notes=content.EXAM_NOTES,
        exam_date=today + timedelta(days=content.EXAM_IN_DAYS)))  # fmt: skip
    snapshot = write_knowledge(layout, course.id)
    store = StudyStore(layout, LocalContext().user_id, "demo-course")
    write_areas(store, course.id, snapshot)
    start = lambda days, hour: datetime.combine(  # noqa: E731
        today - timedelta(days=days),
        time(int(hour), int(hour % 1 * 60)),
        ZoneInfo(zone),
    ).astimezone(UTC)
    record_history(store, course.id, snapshot, start, zone)
    write_lessons(store, course.id, now)
    write_posters(store, course.id, snapshot, now)
    return course.id


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    root = Path(argv[1])
    course_id = build(root)
    print(f"Demo workspace ready: {root.resolve()} (course {course_id})")
    print(
        f"Serve it: LECTUREPILOT_WORKSPACE_ROOT={root.resolve()} ./scripts/start-local.sh"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
