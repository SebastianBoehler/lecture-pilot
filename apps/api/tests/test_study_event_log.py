from __future__ import annotations

import threading
from datetime import timedelta
from pathlib import Path

import pytest

from lecturepilot.study.event_log import (
    EventConflictError,
    EventLog,
    EventLogCorruptError,
)
from lecturepilot.study.events import AnswerCommitted, ItemIssued, SessionStarted
from study_test_helpers import COURSE, T0


def _commit(event_id: str = "e1", attempt: str = "a1", elapsed: int = 30, ts=T0):
    return AnswerCommitted(
        event_id=event_id,
        ts=ts,
        course_id=COURSE,
        item_id=f"q-{attempt}",
        item_revision=1,
        session_id="s",
        attempt_id=attempt,
        answer_ref=f"answers/{attempt}/answer.md",
        could_not_start=False,
        elapsed_s=elapsed,
    )


def _issue(attempt: str = "a1", event_id: str | None = None):
    return ItemIssued(
        event_id=event_id or f"i-{attempt}",
        ts=T0,
        course_id=COURSE,
        item_id=f"q-{attempt}",
        item_revision=1,
        session_id="s",
        attempt_id=attempt,
        mode="new",
    )


def _issued_log(path: Path, *attempts: str) -> EventLog:
    log = EventLog(path)
    for attempt in attempts or ("a1",):
        log.append(_issue(attempt))
    return log


def _session(event_id: str):
    return SessionStarted(event_id=event_id, ts=T0, course_id=COURSE, session_id="s")


def test_append_and_read_round_trip(tmp_path: Path) -> None:
    log = EventLog(tmp_path / "study" / "events.jsonl")
    assert log.read() == []
    first = log.append(_session("e0"))
    log.append(_issue())
    second = log.append(_commit())
    assert first.created and second.created
    assert log.read() == [_session("e0"), _issue(), _commit()]


def test_answer_commit_is_idempotent_on_attempt_and_payload(tmp_path: Path) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    log.append(_commit())
    retry = log.append(_commit(event_id="e-retry", ts=T0 + timedelta(seconds=3)))
    assert not retry.created
    assert retry.event == _commit()
    assert len(log.read()) == 2


def test_conflicting_answer_commit_raises(tmp_path: Path) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    log.append(_commit())
    with pytest.raises(EventConflictError):
        log.append(_commit(event_id="e2", elapsed=99))
    assert len(log.read()) == 2


def test_duplicate_event_id_with_different_payload_raises(tmp_path: Path) -> None:
    log = EventLog(tmp_path / "events.jsonl")
    log.append(_session("e0"))
    assert not log.append(_session("e0")).created
    with pytest.raises(EventConflictError):
        log.append(_commit(event_id="e0"))


def test_corrupt_line_fails_loudly(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    log = EventLog(path)
    log.append(_session("e0"))
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"type": "session_started", "broken\n')
    with pytest.raises(EventLogCorruptError, match="line 2"):
        log.read()
    with pytest.raises(EventLogCorruptError):
        log.append(_session("e1"))


def test_truncated_line_before_the_boundary_is_corrupt_not_skipped(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    EventLog(path).append(_session("e0"))
    with path.open("a", encoding="utf-8") as handle:
        handle.write(_session("e1").model_dump_json()[:20] + "\n")
    with pytest.raises(EventLogCorruptError, match="line 2"):
        EventLog(path).read()


def test_concurrent_appends_keep_every_line_intact(tmp_path: Path) -> None:
    log = EventLog(tmp_path / "events.jsonl")

    def worker(n: int) -> None:
        for k in range(20):
            log.append(_issue(f"a{n}-{k}"))
            log.append(_commit(event_id=f"e{n}-{k}", attempt=f"a{n}-{k}"))

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    events = EventLog(tmp_path / "events.jsonl").read()
    assert len(events) == 200
    assert len({e.event_id for e in events}) == 200


def test_concurrent_identical_commits_store_one(tmp_path: Path) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    results = []

    def worker(n: int) -> None:
        results.append(log.append(_commit(event_id=f"retry-{n}")))

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(r.created for r in results) == 1
    assert len(log.read()) == 2
