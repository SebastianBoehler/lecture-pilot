"""Pipeline step 4: tasks, paired solutions, families and criteria for every source file."""

from __future__ import annotations

import asyncio

from lecturepilot.study.ingest.criteria import derive_criteria, source_pages
from lecturepilot.study.ingest.glossary import used_in
from lecturepilot.study.ingest.join import (
    Draft,
    assign_families,
    attach_solutions,
    drafts_from_tasks,
    solution_coverage,
    task_coverage,
)
from lecturepilot.study.ingest.jobs import Job, bounded, unit
from lecturepilot.study.ingest.solutions import extract_solutions
from lecturepilot.study.ingest.tasks import extract_tasks
from lecturepilot.study.knowledge import Material

ITEM_ROLES = {"exercise_sheet", "past_exam"}
SOLUTION_ROLES = {"solution", "past_exam_solution"}


def paired_solution(source: Material, materials: list[Material]) -> Material | None:
    for material in sorted(materials, key=lambda m: m.path):
        if material.role in SOLUTION_ROLES and (
            material.pairs_with == source.path or source.pairs_with == material.path
        ):
            return material
    return None


def _sealed(job: Job):
    return job.sealed if job.sealed is not None else job.cache_only


async def harvest_items(job: Job, materials: list[Material]) -> list[Draft]:
    """Drafts from every source; sealed papers only through isolated sealed calls."""
    sources = [m for m in materials if m.role in ITEM_ROLES and m.status == "ready"]

    async def one(source: Material) -> list[Draft]:
        runner = _sealed(job) if source.sealed else job.runner
        manifest = job.manifests[source.path]
        windows = await unit(
            job,
            "tasks",
            source.path,
            lambda: extract_tasks(runner, job.paths, manifest, source.role),
        )
        if windows is None:
            return []
        drafts = drafts_from_tasks(source.path, source.digest, source.role, windows)
        job.coverage.setdefault(source.path, []).append(  # sealed coverage is never served
            task_coverage(windows, drafts, manifest.page_count)
        )
        solution = paired_solution(source, materials)
        if solution is not None and solution.status == "ready":
            if solution.sealed and not source.sealed:
                return drafts  # an owner-sealed solution is never read for an open sheet
            labels = [d.label for d in drafts]
            sol_runner = _sealed(job) if source.sealed else job.runner
            sol_manifest = job.manifests[solution.path]
            sol_windows = await unit(
                job,
                "solutions",
                solution.path,
                lambda: extract_solutions(sol_runner, job.paths, sol_manifest, labels),
            )
            if sol_windows is not None:
                attach_solutions(drafts, sol_windows)
                job.coverage.setdefault(solution.path, []).append(
                    solution_coverage(sol_windows, drafts, sol_manifest.page_count)
                )
        return drafts

    drafts = [d for group in await bounded([one(s) for s in sources]) for d in group]
    assign_families(drafts)
    sealed = {m.path for m in materials if m.sealed}

    async def criteria(draft: Draft) -> None:
        runner = _sealed(job) if draft.path in sealed else job.runner

        async def derive() -> dict:
            source = (
                "" if draft.reference else await asyncio.to_thread(source_pages, job.paths, draft)
            )
            # The glossary comes from open material, so a sealed paper's call never sees it.
            terms = [] if draft.path in sealed else used_in(draft.visible_text, job.glossary)
            return await derive_criteria(runner, draft, source, job.course_title, terms)

        found = await unit(job, "criteria", draft.path, derive)
        if found is not None:
            job.harvest.criteria[draft.id] = found
            if not draft.reference:
                job.harvest.report["generated_criteria"].append(draft.id)

    await bounded([criteria(d) for d in drafts])
    job.harvest.drafts = drafts
    paired = {p.path for s in sources if (p := paired_solution(s, materials))}
    job.harvest.report["unpaired_solutions"] = sorted(
        m.path for m in materials if m.role in SOLUTION_ROLES and m.path not in paired
    )
    return drafts
