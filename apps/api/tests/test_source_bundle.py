from pathlib import Path

import pytest

from lecturepilot.sources.source_bundle import scan_source_bundle
from lecturepilot.core.workspace_fs import WorkspaceFSError


def test_source_bundle_scans_material_types(tmp_path: Path) -> None:
    root = tmp_path / "course"
    _write(root / "Lecture03-eng.tex")
    _write(root / "Lecture03-eng.md")
    _write(root / "images" / "Ch3" / "diagram.pdf")
    _write(root / "images" / "Ch3" / "figure.png")
    _write(root / "videos" / "demo.mp4")
    _write(root / "code" / "notebook.ipynb")
    _write(root / "code" / "demo.py")
    _write(root / "code" / "solver.cpp")
    _write(root / "code" / "analysis.R")
    _write(root / "slides" / "lecture.pptx")
    _write(root / "notes" / "reader.docx")
    _write(root / "data" / "results.xlsx")
    _write(root / "canvas" / "lectures" / "lecture-03" / "index.md")
    _write(root / ".git" / "HEAD")
    _write(root / ".lecturepilot-previews" / "preview.png")
    _write(root / "generated-slides" / "lecture-03" / "slide-001.png")

    files = scan_source_bundle(root)

    assert [(item.path, item.kind) for item in files] == [
        ("Lecture03-eng.md", "markdown"),
        ("Lecture03-eng.tex", "latex"),
        ("canvas/lectures/lecture-03/index.md", "markdown"),
        ("code/analysis.R", "code"),
        ("code/demo.py", "code"),
        ("code/notebook.ipynb", "notebook"),
        ("code/solver.cpp", "code"),
        ("data/results.xlsx", "spreadsheet"),
        ("generated-slides/lecture-03/slide-001.png", "image"),
        ("images/Ch3/diagram.pdf", "pdf"),
        ("images/Ch3/figure.png", "image"),
        ("notes/reader.docx", "document"),
        ("slides/lecture.pptx", "presentation"),
        ("videos/demo.mp4", "video"),
    ]


def test_source_bundle_rejects_symlinked_files(tmp_path: Path) -> None:
    root = tmp_path / "course"
    outside = tmp_path / "private.md"
    _write(outside)
    root.mkdir()
    (root / "linked.md").symlink_to(outside)

    with pytest.raises(WorkspaceFSError, match="Symbolic links"):
        scan_source_bundle(root)


def _write(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("demo", encoding="utf-8")
