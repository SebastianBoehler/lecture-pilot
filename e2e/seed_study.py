"""Seed only the disposable workspace created by Playwright's API server."""

from pathlib import Path

from ingest_helpers import make_course
from study_api_support import snapshot
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.snapshot_store import write_snapshot


def main():
    root = Path("test-results/workspace")
    assert (root / ".standalone").read_text() == "LecturePilot\n"
    layout, course_id = make_course(root.absolute())
    knowledge, materials = snapshot(course_id, sealed=True)
    write_snapshot(KnowledgePaths(layout, course_id), knowledge, materials, {}, {})
    print(course_id)


if __name__ == "__main__":
    main()
