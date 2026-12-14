"""Pipeline step 5-6: concept graph, item tagging and generated gap items."""

from __future__ import annotations

import asyncio

from lecturepilot.study.course_order import material_ranks, position
from lecturepilot.study.ingest.assemble import authentic_items
from lecturepilot.study.ingest.assemble_concepts import (
    ResolvedConcept,
    apply_edges,
    resolve_concepts,
)
from lecturepilot.study.ingest.assemble_items import is_applied
from lecturepilot.study.ingest.candidates import extract_candidates
from lecturepilot.study.ingest.edges import propose_edges
from lecturepilot.study.ingest.gap_checks import GAP_SLOTS, needed_forms, top_up
from lecturepilot.study.ingest.gaps import fill_gap
from lecturepilot.study.ingest.jobs import Job, bounded, finish_steps, unit
from lecturepilot.study.ingest.merge import merge_candidates
from lecturepilot.study.ingest.glossary import abbreviations
from lecturepilot.study.ingest.page_store import page_texts, read_page_text
from lecturepilot.study.ingest.records import FileCoverage, Overrides, PageCoverage
from lecturepilot.study.ingest.tagging import TAG_BATCH, tag_items
from lecturepilot.study.knowledge import Item, Material

TEACHING_ROLES = {"slides", "script", "notes", "formula_sheet"}
FALLBACK_ROLES = {"exercise_sheet", "past_exam", "other"}
MAX_EXCERPTS = 4


def concept_sources(materials: list[Material]) -> list[Material]:
    """Teaching material; without any, the open task material. Never solutions or sealed."""
    ready = [m for m in materials if m.status == "ready" and not m.sealed]
    teaching = [m for m in ready if m.role in TEACHING_ROLES]
    return teaching or [m for m in ready if m.role in FALLBACK_ROLES]


def course_glossary(job: Job, materials: list[Material]) -> dict[str, str]:
    """Abbreviations defined on the open concept sources (never sealed material)."""
    texts = [
        text
        for m in concept_sources(materials)
        if m.path in job.manifests
        for text in page_texts(job.paths, job.manifests[m.path]).values()
    ]
    return abbreviations(texts)


async def build_concepts(job: Job, materials: list[Material]) -> tuple[list[dict], dict, dict]:
    candidates: dict[str, dict] = {}
    incomplete: list[str] = []

    async def one(material: Material) -> None:
        manifest = job.manifests[material.path]
        windows = await unit(
            job,
            "candidates",
            material.path,
            lambda: extract_candidates(job.runner, job.paths, manifest, job.language),
        )
        if windows is None:
            incomplete.append(material.path)
            return
        pages = []
        for record in windows:
            ids = {c["title"]: c["id"] for c in record["output"]["candidates"]}
            for found in record["output"]["candidates"]:
                candidates[found["id"]] = found
            for entry in record["output"]["pages"]:
                hits = [ids[t] for t in entry["labels"] if t in ids]
                pages.append(
                    PageCoverage(
                        page=entry["page"],
                        item_ids=hits,
                        no_item_reason=None if hits else entry["no_item_reason"] or "no concept",
                    )
                )
        job.coverage.setdefault(material.path, []).append(
            FileCoverage(step="concepts", pages=pages, pages_total=manifest.page_count)
        )

    await bounded([one(m) for m in concept_sources(materials)])
    finish_steps(job, "candidates")
    state = await unit(
        job,
        "merge",
        None,
        lambda: merge_candidates(
            job.runner, job.paths, candidates, prune=not incomplete, language=job.language
        ),
    )
    if state is None:
        return [], candidates, {}
    edges = None
    if state:
        listing = in_teaching_order(state, candidates, materials)
        edges = await unit(job, "edges", None, lambda: propose_edges(job.runner, listing))
    return state, candidates, edges or {}


def in_teaching_order(state: list[dict], candidates: dict, materials: list[Material]) -> list[dict]:
    """Merged concepts by where the open teaching material first covers them, labelled."""
    ranks = material_ranks(materials)
    paths = {m.digest: m.path for m in materials}
    spots = {
        c["id"]: position(
            (
                (found["digest"], anchor["page"])
                for cid in c.get("candidate_ids", [])
                if (found := candidates.get(cid))
                for anchor in found.get("anchors", [])
            ),
            ranks,
        )
        for c in state
    }
    by_rank = {rank: paths[digest] for digest, rank in ranks.items()}
    out = []
    for c in sorted(state, key=lambda c: (spots[c["id"]], c["id"])):
        rank, page = spots[c["id"]]
        out.append({**c, "where": f"{by_rank[rank]} p.{page}" if rank in by_rank else ""})
    return out


async def tag_all(job: Job, state: list[dict], sealed_paths: set[str]) -> None:
    drafts = job.harvest.drafts
    open_drafts = [d for d in drafts if d.path not in sealed_paths]
    sealed_drafts = [d for d in drafts if d.path in sealed_paths]
    tags: dict[str, list[str]] = {}
    ordered = sorted(open_drafts, key=lambda d: d.id)
    for start in range(0, len(ordered) if state else 0, TAG_BATCH):
        chunk = ordered[start : start + TAG_BATCH]
        # `into=tags` keeps the chunk's cached and fresh tags when one task fails (an edited
        # concept list or a new glossary key misses the cache for that task only).
        await unit(
            job, "tag", None, lambda c=chunk: tag_items(job.runner, c, state, job.glossary, tags)
        )
    papers: dict[str, list] = {}
    for draft in sealed_drafts:
        papers.setdefault(draft.path, []).append(draft)
    isolated = job.sealed if job.sealed is not None else job.cache_only
    for path, group in sorted(papers.items()) if state else ():
        # One isolated call per sealed paper: its own items plus the concept list only (no
        # glossary: it is read from open material).
        await unit(job, "tag", path, lambda g=group: tag_items(isolated, g, state, into=tags))
    job.harvest.tags = tags


async def resolve(
    job: Job,
    state: list[dict],
    candidates: dict,
    edges: dict,
    overrides: Overrides,
    materials: list[Material],
) -> tuple[list[ResolvedConcept], list[Item]]:
    sealed_digests = {m.digest for m in materials if m.sealed}
    sealed_paths = {m.path for m in materials if m.sealed}

    def page_text(digest: str, page: int) -> str | None:
        manifest = next((m for m in job.manifests.values() if m.digest == digest), None)
        if manifest is None or not 1 <= page <= manifest.pages_extracted:
            return None
        return read_page_text(job.paths, digest, page)

    def work():
        concepts, remap = resolve_concepts(
            state, candidates, overrides, sealed_digests, page_text, job.harvest.report
        )
        apply_edges(concepts, edges, remap, job.harvest.report)
        items = authentic_items(job.harvest, overrides, sealed_paths, lambda c: remap.get(c, c))
        return concepts, items

    return await asyncio.to_thread(work)


async def fill_gaps(job: Job, concepts: list[ResolvedConcept], items: list[Item]) -> None:
    active = [i for i in items if i.status == "active"]

    async def one(concept: ResolvedConcept) -> None:
        mine = [i for i in active if concept.id in i.concept_ids]
        slots = needed_forms(len(mine), sum(1 for i in mine if is_applied(i)))
        if not slots:
            return
        anchors = {
            f"E{n}": [a.material_digest, a.page]
            for n, a in enumerate(concept.anchors[:MAX_EXCERPTS], start=1)
        }
        if not anchors:
            job.harvest.report["gap_skipped"].append(
                {"concept_id": concept.id, "reason": "no anchored excerpt"}
            )
            return
        excerpts = await asyncio.to_thread(
            lambda: {ref: read_page_text(job.paths, *spot) for ref, spot in anchors.items()}
        )
        summary = {"title": concept.title, "summary": concept.summary, "kind": concept.kind}
        result = await unit(
            job,
            "gaps",
            None,
            lambda: fill_gap(job.runner, summary, excerpts, GAP_SLOTS, job.language),
        )
        if result is None:
            return
        kept = {**result, "items": top_up(result["items"], slots)}
        job.harvest.gaps[concept.id] = {"result": kept, "anchors": anchors}
        for _, reasons in result["hidden"]:
            job.harvest.report["hidden_gap_items"].append(
                {"concept_id": concept.id, "reason": "; ".join(reasons)}
            )

    await bounded([one(c) for c in concepts])
