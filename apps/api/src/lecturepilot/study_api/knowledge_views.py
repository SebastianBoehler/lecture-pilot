"""Project ingestion status, concepts and the item bank onto the knowledge wire shapes.

Nothing private leaves here: items go through `bank_item_view` (public fields, filtered
anchors), sealed items are absent and only counted, and the cost is a local estimate.
"""

from __future__ import annotations

import json
from pathlib import Path

from lecturepilot.core.durable_files import exclusive_file_lock
from lecturepilot.study.ingest.records import FileStatus, IngestStatus, MaterialsFile
from lecturepilot.study.knowledge import KnowledgeSnapshot, Material
from lecturepilot.study_api.knowledge_models import (
    Counts,
    IngestionView,
    MaterialView,
    StepView,
)

HIDDEN_STATUSES = frozenset({"sealed", "quarantined"})


def ingest_cost(usage_log: Path, course_id: str) -> float | None:
    """Sum of priced `ingest.*` calls for this course (None when nothing could be priced)."""
    if not usage_log.exists():
        return None
    total, priced = 0.0, False
    with exclusive_file_lock(usage_log), usage_log.open("rb") as log:
        for line in log:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            stage = str(row.get("stage") or "")
            if row.get("course_id") != course_id or not stage.startswith("ingest."):
                continue
            if isinstance(cost := row.get("estimated_cost_usd"), int | float):
                total, priced = total + float(cost), True
    return round(total, 6) if priced else None


def _file_status(status: IngestStatus, path: str) -> FileStatus | None:
    return status.files.get(path) or next(
        (f for f in status.files.values() if f.path == path), None
    )


def material_view(m: Material, status: IngestStatus, pending_seal: bool) -> MaterialView:
    file = _file_status(status, m.path)
    return MaterialView(
        path=m.path,
        kind=m.kind,
        role=m.role,
        role_source=m.role_source,
        pairs_with=m.pairs_with,
        sealed=m.sealed,
        seal_decision_pending=pending_seal and m.role == "past_exam",
        page_count=m.page_count,
        pages_extracted=m.pages_extracted,
        status=m.status,
        error=m.error or (file.error if file else None),
        duplicate_of=file.duplicate_of if file else None,
    )


def _unbuilt_file(file: FileStatus, running: bool) -> MaterialView:
    status = "failed" if file.error else "extracting" if running else "pending"
    return MaterialView(
        path=file.path,
        kind=file.kind,
        role=None,
        role_source=None,
        pairs_with=None,
        sealed=False,
        seal_decision_pending=False,
        page_count=file.page_count,
        pages_extracted=file.pages_extracted,
        status=status,
        error=file.error,
        duplicate_of=file.duplicate_of,
    )


def counts(snapshot: KnowledgeSnapshot | None) -> Counts:
    items = snapshot.items if snapshot else []
    shown = [i for i in items if i.status not in HIDDEN_STATUSES]
    return Counts(
        concepts=len(snapshot.concepts) if snapshot else 0,
        items_authentic=sum(1 for i in shown if i.authentic),
        items_generated=sum(1 for i in shown if not i.authentic),
        items_hidden=len(items) - len(shown),
    )


def ingestion_view(
    status: IngestStatus,
    materials: MaterialsFile,
    snapshot: KnowledgeSnapshot | None,
    cost: float | None,
    *,
    live: bool,
) -> IngestionView:
    pending_seal = materials.seal.seal_decision_pending or status.seal_decision_pending
    files = [material_view(m, status, pending_seal) for m in materials.materials]
    known = {f.path for f in files}
    running = status.state == "running" and live
    files += [_unbuilt_file(f, running) for f in status.files.values() if f.path not in known]
    steps = [
        StepView(
            name=name,
            state=step.state,
            done=step.calls + step.cached,
            total=step.calls + step.cached if step.state in ("done", "skipped") else None,
            calls=step.calls,
            cached=step.cached,
            error=step.errors[-1] if step.errors else None,
        )
        for name, step in status.steps.items()
    ]
    warnings = [f"{f.path}: {f.error}" for f in files if f.error]
    warnings += [f"{s.name}: {s.error}" for s in steps if s.error]
    if pending_seal:
        warnings.append(materials.seal.reason or "Decide whether to seal the past exam.")
    if status.stale and not running:
        warnings.append("Your changes take full effect after the next build.")
    if status.state == "succeeded":
        failed = any(f.status == "failed" for f in files) or any(s.state == "failed" for s in steps)
        state = "partial" if failed else "done"
    elif status.state == "running" and not live:
        state = "interrupted"  # the status file outlived its job (e.g. an API restart)
    else:
        state = status.state
    return IngestionView(
        state=state,
        job_id=status.job_id,
        started_at=status.started_at,
        finished_at=status.finished_at,
        error=status.error,
        revision=status.revision,
        stale=status.stale,
        seal_decision_pending=pending_seal,
        seal_reason=materials.seal.reason or None,
        steps=steps,
        files=files,
        counts=counts(snapshot),
        cost_usd_estimate=cost,
        warnings=warnings,
    )
