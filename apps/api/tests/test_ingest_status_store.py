"""Status writes never let an older snapshot land over a newer one."""

import threading
import time

from lecturepilot.core.storage_layout import StorageLayout
from lecturepilot.study.ingest import status_store
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import IngestStatus

from ingest_helpers import make_course


def test_a_slow_earlier_save_cannot_overwrite_the_final_state(tmp_path, monkeypatch):
    layout, course_id = make_course(tmp_path)
    paths = KnowledgePaths(StorageLayout(tmp_path), course_id)
    paths.status.parent.mkdir(parents=True, exist_ok=True)
    status = IngestStatus(course_id=course_id, state="running")
    real_write = status_store.atomic_write_json
    first = threading.Event()

    def slow_once(path, payload):
        if not first.is_set():
            first.set()
            time.sleep(0.2)  # a cancelled task's save still running in its worker thread
        real_write(path, payload)

    monkeypatch.setattr(status_store, "atomic_write_json", slow_once)
    worker = threading.Thread(target=status_store.write_status, args=(paths, status))
    worker.start()
    first.wait()
    status.state = "failed"
    status_store.write_status(paths, status)
    worker.join()
    assert status_store.read_status(paths).state == "failed"
