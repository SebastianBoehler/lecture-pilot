from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from lecturepilot.sources.course_material_formats import SOURCE_SUFFIXES
from lecturepilot.core.workspace_capability import CapabilityRoot, WorkspaceCapability
from lecturepilot.core.workspace_fs import WorkspaceFS


@dataclass(frozen=True)
class SourceBundleFile:
    path: str
    kind: str
    size_bytes: int
    sha256: str | None = None


def scan_source_bundle(root: Path) -> list[SourceBundleFile]:
    if not root.exists():
        return []
    workspace = WorkspaceFS(WorkspaceCapability((CapabilityRoot("/source", root, writable=False),)))
    files = []
    for item in sorted(workspace.files("/source"), key=lambda item: item.logical):
        path = item.path
        kind = SOURCE_SUFFIXES.get(path.suffix.lower())
        if kind:
            files.append(
                SourceBundleFile(
                    path=path.relative_to(root).as_posix(),
                    kind=kind,
                    size_bytes=path.stat().st_size,
                )
            )
    return files
