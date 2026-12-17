"""The ingestion workflow: extract -> roles -> seal -> items -> concepts -> gaps -> snapshot.

Sealing is decided right after role classification and before any other model call; from
then on a guard refuses requests carrying sealed text, and sealed papers are extracted only
in isolated calls (`sealed_extraction`). Every model result is saved as an
artifact, so a re-run after a crash or after adding files only performs missing work.
"""

from __future__ import annotations

import asyncio

from lecturepilot.core.durable_files import atomic_write_json
from lecturepilot.courses.course_store import locked_course_state
from lecturepilot.sources.source_index import refresh_course_source_index
from lecturepilot.study.ingest.assemble import build_snapshot
from lecturepilot.study.ingest.extract import extract_file, is_material
from lecturepilot.study.ingest.criterion_tags import map_criteria
from lecturepilot.study.ingest.ground import ground_criteria
from lecturepilot.study.ingest.jobs import Job, bounded, finish_all, finish_steps, unit
from lecturepilot.study.ingest.overrides import read_overrides
from lecturepilot.study.ingest.page_store import read_manifest
from lecturepilot.study.ingest.pipeline_concepts import (
    build_concepts,
    course_glossary,
    fill_gaps,
    resolve,
    tag_all,
)
from lecturepilot.study.ingest.pipeline_items import harvest_items
from lecturepilot.study.ingest.prompts import PROMPT_VERSIONS
from lecturepilot.study.ingest.roles import classify_role
from lecturepilot.study.ingest.seal_guard import SealGuard
from lecturepilot.study.ingest.sealed_extraction import IsolationGuard
from lecturepilot.study.ingest.settle import settle_materials
from lecturepilot.study.ingest.records import FileStatus, MaterialsFile
from lecturepilot.study.ingest.snapshot_store import (
    read_materials,
    read_snapshot,
    write_materials,
    write_snapshot,
)


class RolesIncomplete(RuntimeError):
    pass


def snapshot_index(job: Job):
    """Copy the source index under the course lock; parsing happens after it is released."""
    paths = job.paths
    with locked_course_state(paths.layout, paths.course_id):
        index = refresh_course_source_index(
            course_id=paths.course_id,
            uploads_dir=paths.uploads,
            index_path=paths.layout.course_source_index_path(paths.course_id),
        )
    return list(index.files)


async def run_pipeline(job: Job) -> str | None:
    paths = job.paths
    files = await asyncio.to_thread(snapshot_index, job)
    overrides = await asyncio.to_thread(read_overrides, paths)
    previous = await asyncio.to_thread(read_materials, paths)
    uploads = paths.uploads
    seen: dict[str, str] = {}
    for file in files:
        job.status.files[file.path] = FileStatus(path=file.path, digest=file.sha256, kind=file.kind)
        if not await asyncio.to_thread(is_material, file, files, uploads):
            job.status.files[file.path].steps["extract"] = "skipped"
            continue
        if file.sha256 in seen:
            job.status.files[file.path].duplicate_of = seen[file.sha256]
            continue
        seen[file.sha256] = file.path
        if job.offline:
            manifest = await asyncio.to_thread(read_manifest, paths, file.sha256)
            if manifest is not None:
                job.manifests[file.path] = manifest
            continue
        manifest = await unit(
            job,
            "extract",
            file.path,
            lambda f=file: asyncio.to_thread(extract_file, paths, f, files),
        )
        if manifest is not None:
            job.manifests[file.path] = manifest
            entry = job.status.files[file.path]
            entry.page_count, entry.pages_extracted = manifest.page_count, manifest.pages_extracted
            entry.error = manifest.error
            entry.steps["extract"] = "done" if manifest.status == "ready" else "failed"
    finish_steps(job, "extract")
    await job.save()

    names = sorted(job.manifests)
    roles = dict(
        zip(
            names,
            await bounded(
                [
                    unit(
                        job,
                        "role",
                        name,
                        lambda m=job.manifests[name]: classify_role(job.runner, paths, m, names),
                    )
                    for name in names
                ]
            ),
        )
    )
    finish_steps(job, "role")
    missing = [n for n in names if roles[n] is None and n not in overrides.roles]
    materials, seal = settle_materials(job.manifests, roles, overrides, previous.seal)
    job.status.seal_decision_pending = seal.seal_decision_pending
    await asyncio.to_thread(
        write_materials,
        paths,
        MaterialsFile(materials=materials, seal=seal, coverage=previous.coverage),
    )
    if missing and not job.offline:
        raise RolesIncomplete(
            f"Role classification failed for {len(missing)} file(s); sealing cannot be decided. "
            "Run ingestion again."
        )
    sealed = [job.manifests[m.path] for m in materials if m.sealed]
    open_ = [job.manifests[m.path] for m in materials if not m.sealed]
    guard = await asyncio.to_thread(SealGuard, paths, sealed, open_)
    job.runner.guard = guard
    if job.sealed is not None:
        job.sealed.guard = await asyncio.to_thread(IsolationGuard, paths, sealed, open_)
    job.harvest.materials = materials
    job.glossary = await asyncio.to_thread(course_glossary, job, materials)

    await harvest_items(job, materials)
    finish_steps(job, "tasks", "solutions", "criteria")
    state, candidates, edges = await build_concepts(job, materials)
    finish_steps(job, "candidates", "merge", "edges")
    sealed_paths = {m.path for m in materials if m.sealed}
    await tag_all(job, state, sealed_paths)
    await ground_criteria(job, state, candidates, sealed_paths)
    finish_steps(job, "ground")
    await map_criteria(job, state, sealed_paths)
    finish_steps(job, "tag")
    concepts, items = await resolve(job, state, candidates, edges, overrides, materials)
    await fill_gaps(job, concepts, items)
    finish_steps(job, "gaps", "gap-critic", "gap-repair")
    finish_all(job)
    return await asyncio.to_thread(_persist, job, concepts, items, overrides, seal)


def _persist(job, concepts, items, overrides, seal) -> str | None:
    paths = job.paths
    if not concepts and not items:
        return None  # keep the previous snapshot rather than replace it with an empty one
    previous = read_snapshot(paths)
    snapshot = build_snapshot(paths.course_id, job.harvest, concepts, items, overrides, previous)
    materials = MaterialsFile(materials=job.harvest.materials, seal=seal, coverage=job.coverage)
    notes = {
        "quarantined_edges": job.harvest.report["quarantined_edges"],
        "rejected_anchors": job.harvest.report["rejected_anchors"],
    }
    write_snapshot(paths, snapshot, materials, notes, PROMPT_VERSIONS)
    atomic_write_json(paths.report, {"revision": snapshot.revision, **job.harvest.report})
    return snapshot.revision
