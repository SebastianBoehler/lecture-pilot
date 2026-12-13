#!/usr/bin/env python3
"""Opt-in live smoke run of course ingestion on a local folder. Not part of CI.

Copies the folder's supported files into a fresh, private workspace (a temporary directory
unless --workspace is given), runs the full ingestion workflow with the configured provider
(LECTUREPILOT_MODEL plus its API key, optionally LECTUREPILOT_UTILITY_MODEL and
LECTUREPILOT_CRITIC_MODEL) and prints coverage, counts, calls and tokens. No course text is
printed. Re-running with the same --workspace resumes from saved artifacts.

    PYTHONPATH=apps/api/src python scripts/ingest_smoke.py local-course-materials/<course> \
        [--workspace .lecturepilot-smoke] [--price-in 1.25 --price-out 10]
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path


def main() -> None:
    args = _arguments()
    from lecturepilot.runtime_env import load_project_env

    load_project_env()
    source = args.folder.resolve()
    if not source.is_dir():
        raise SystemExit(f"Not a folder: {source}")
    workspace = args.workspace.resolve() if args.workspace else Path(tempfile.mkdtemp())
    print(f"workspace: {workspace}")
    asyncio.run(_run(source, workspace, args))


async def _run(source: Path, workspace: Path, args) -> None:
    from lecturepilot.core.models import ProviderCapability
    from lecturepilot.core.storage_layout import StorageLayout
    from lecturepilot.courses.course_store import (
        CourseInput,
        create_course,
        list_courses,
    )
    from lecturepilot.llm.model_usage import ModelUsageRecorder
    from lecturepilot.llm.providers import ProviderRegistry
    from lecturepilot.sources.course_material_formats import SOURCE_SUFFIXES
    from lecturepilot.study.ingest.model_client import NativeIngestModel
    from lecturepilot.study.ingest.service import IngestionService

    settings = ProviderRegistry.from_env().require_ready(
        [ProviderCapability.CHAT, ProviderCapability.STRUCTURED_JSON]
    )
    layout = StorageLayout(workspace)
    existing = [c for c in list_courses(layout) if c.title == source.name[:200]]
    course_id = (
        existing[0].id
        if existing
        else create_course(
            layout, CourseInput(title=source.name[:200], language=args.language)
        ).id
    )
    uploads = layout.course_uploads_dir(course_id)
    copied = 0
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if (
            path.is_file()
            and not path.is_symlink()
            and path.suffix.lower() in SOURCE_SUFFIXES
            and not any(part.startswith(".") for part in relative.parts)
        ):
            target = uploads / relative
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
                copied += 1
    print(f"course: {course_id}  files copied: {copied}  model: {settings.model}")

    recorder = ModelUsageRecorder(workspace)
    service = IngestionService(layout, lambda: NativeIngestModel(settings, recorder))
    await service.start_ingestion(course_id)
    status = await service.wait(course_id)
    public = await service.public_knowledge(course_id)
    snapshot = await service.knowledge_snapshot(course_id)
    _report(status, public, snapshot, args)
    if status.state != "succeeded":
        sys.exit(1)


def _report(status, public, snapshot, args) -> None:
    print(f"\nstate: {status.state}  revision: {status.revision}")
    if status.error:
        print(f"error: {status.error}")
    print(f"seal: {public.seal.decision}  pending: {public.seal_decision_pending}")
    print("\nfiles (pages extracted/total, role, coverage by step):")
    for entry in public.materials:
        m = entry.material
        covered = ", ".join(
            f"{c.step} {sum(1 for p in c.pages if p.item_ids or p.no_item_reason)}/{c.pages_total}"
            for c in entry.coverage
        )
        flags = " SEALED" if m.sealed else ""
        error = f"  error: {m.error}" if m.error else ""
        print(
            f"  {m.path}: {m.pages_extracted}/{m.page_count} {m.role}{flags} [{covered}]{error}"
        )
    for path, entry in sorted(status.files.items()):
        if entry.duplicate_of or entry.steps.get("extract") == "skipped":
            print(
                f"  {path}: {'duplicate of ' + entry.duplicate_of if entry.duplicate_of else 'dependency'}"
            )
    if snapshot is not None:
        origins = Counter(i.origin for i in snapshot.items)
        statuses = Counter(i.status for i in snapshot.items)
        bases = Counter(c.weight_basis for c in snapshot.concepts)
        edges = sum(len(c.prerequisites) for c in snapshot.concepts)
        print(
            f"\nconcepts: {len(snapshot.concepts)}  prerequisite edges: {edges}  bases: {dict(bases)}"
        )
        print(
            f"items: {len(snapshot.items)}  by origin: {dict(origins)}  by status: {dict(statuses)}"
        )
    print("\nstep          calls cached  input_tok output_tok errors")
    total_in = total_out = 0
    for name, step in sorted(status.steps.items()):
        total_in, total_out = (
            total_in + step.input_tokens,
            total_out + step.output_tokens,
        )
        print(
            f"  {name:<12}{step.calls:>5}{step.cached:>7}{step.input_tokens:>11}"
            f"{step.output_tokens:>11}{len(step.errors):>7}"
        )
        for error in step.errors[-3:]:
            print(f"      {error}")
    unknown = sum(s.tokens_unknown for s in status.steps.values())
    print(
        f"  total tokens: in {total_in}, out {total_out}, calls without usage {unknown}"
    )
    if args.price_in is not None and args.price_out is not None:
        cost = total_in / 1e6 * args.price_in + total_out / 1e6 * args.price_out
        print(f"  estimated cost: ${cost:.4f} (cached-input discounts not applied)")


def _arguments():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--workspace", type=Path, help="reuse to resume; default: a temp dir"
    )
    parser.add_argument("--language", choices=["en", "de"], default="en")
    parser.add_argument("--price-in", type=float, help="USD per million input tokens")
    parser.add_argument("--price-out", type=float, help="USD per million output tokens")
    return parser.parse_args()


if __name__ == "__main__":
    main()
