"""Event-log durability and write-time binding (review B1, B2, B6, nit 2)."""

from __future__ import annotations

import math
import os
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from lecturepilot.study.event_log import EventConflictError, EventLog
from lecturepilot.study.event_rules import EventRejectedError
from lecturepilot.study.events import (
    ConfidenceRated,
    CriterionVerdict,
    Graded,
    HelpOpened,
    ReferenceRevealed,
    SelfMarkSkipped,
    SessionStarted,
)
from study_test_helpers import COURSE, T0
from test_study_event_log import _commit, _issue, _issued_log, _session


def _graded(score: float) -> dict:
    return dict(
        event_id="g1",
        ts=T0,
        course_id=COURSE,
        session_id="s",
        attempt_id="a1",
        grader="deterministic",
        criteria_verdicts=[CriterionVerdict(id="k1", met=True)],
        score=score,
        uncertain=False,
    )


@pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan])
def test_non_finite_numbers_are_rejected_before_they_reach_the_log(value: float) -> None:
    with pytest.raises(ValidationError):
        Graded(**_graded(value))


def test_short_write_is_rolled_back_and_the_log_stays_appendable(tmp_path, monkeypatch) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    real_write = os.write
    calls = {"n": 0}

    def flaky(fd: int, data) -> int:
        calls["n"] += 1
        if calls["n"] == 1:
            real_write(fd, bytes(data[:10]))
            raise OSError("disk full")
        return real_write(fd, data)

    monkeypatch.setattr(os, "write", flaky)
    with pytest.raises(OSError, match="disk full"):
        log.append(_commit())
    assert log.read() == [_issue()]
    assert log.append(_commit()).created
    assert log.read() == [_issue(), _commit()]


def test_partial_writes_are_completed_not_left_as_a_tail(tmp_path, monkeypatch) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    real_write = os.write
    monkeypatch.setattr(os, "write", lambda fd, data: real_write(fd, bytes(data[:10])))
    assert log.append(_commit()).created
    assert log.read() == [_issue(), _commit()]


def test_failed_fsync_is_rolled_back_so_a_retry_writes_again(tmp_path, monkeypatch) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    real_fsync = os.fsync
    calls = {"n": 0}

    def failing_once(fd: int) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("EIO")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", failing_once)
    with pytest.raises(OSError, match="EIO"):
        log.append(_commit())
    assert log.read() == [_issue()]
    retry = log.append(_commit(event_id="e-retry"))
    assert retry.created  # written and synced again, not acknowledged as a duplicate
    assert log.read() == [_issue(), _commit(event_id="e-retry")]


def test_duplicate_retry_syncs_before_acknowledging(tmp_path, monkeypatch) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    log.append(_commit())
    synced: list[int] = []
    real_fsync = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (synced.append(fd), real_fsync(fd))[1])
    assert not log.append(_commit(event_id="e-retry")).created
    assert len(synced) == 2  # the file and its directory


def test_new_log_file_syncs_its_directory(tmp_path, monkeypatch) -> None:
    opened: list[str] = []
    real_open = os.open

    def tracking(path, flags, *args):
        opened.append(str(path))
        return real_open(path, flags, *args)

    monkeypatch.setattr(os, "open", tracking)
    EventLog(tmp_path / "study" / "events.jsonl").append(_session("e0"))
    assert str((tmp_path / "study").resolve()) in opened


def test_crash_tail_is_uncommitted_and_removed_by_the_next_append(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    EventLog(path).append(_session("e0"))
    with path.open("a", encoding="utf-8") as handle:
        handle.write(_session("e1").model_dump_json()[:20])  # never acknowledged
    log = EventLog(path)
    assert log.read() == [_session("e0")]
    assert log.append(_session("e2")).created
    assert log.read() == [_session("e0"), _session("e2")]
    assert path.read_bytes().endswith(b"\n")


def test_retry_reusing_an_unrelated_event_id_is_a_conflict(tmp_path: Path) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    log.append(_commit())
    log.append(SessionStarted(event_id="e-other", ts=T0, course_id=COURSE, session_id="s"))
    with pytest.raises(EventConflictError):
        log.append(_commit(event_id="e-other"))


def test_commit_must_follow_an_issue_for_the_same_item(tmp_path: Path) -> None:
    log = EventLog(tmp_path / "events.jsonl")
    with pytest.raises(EventRejectedError, match="not issued"):
        log.append(_commit())
    log.append(_issue())
    wrong = _commit().model_copy(update={"item_id": "other"})
    with pytest.raises(EventRejectedError, match="was issued for"):
        log.append(wrong)
    wrong_revision = _commit().model_copy(update={"item_revision": 2})
    with pytest.raises(EventRejectedError, match="was issued for"):
        log.append(wrong_revision)


def test_grades_and_callbacks_need_a_committed_matching_attempt(tmp_path: Path) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    grade = Graded(**_graded(1.0), item_id="q-a1", item_revision=1)
    with pytest.raises(EventRejectedError, match="before its commit"):
        log.append(grade)
    log.append(_commit())
    stale = grade.model_copy(update={"item_id": "q-other"})
    with pytest.raises(EventRejectedError, match="was issued for"):
        log.append(stale)
    assert log.append(grade).created


def test_second_issue_of_an_open_item_must_resume(tmp_path: Path) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    second_tab = _issue("a2").model_copy(update={"item_id": "q-a1"})
    with pytest.raises(EventRejectedError, match="resume"):
        log.append(second_tab)
    log.append(_commit())
    assert log.append(second_tab).created  # a later repeat after the commit is allowed


def _help(before: bool, attempt: str | None = "a1", **extra) -> HelpOpened:
    return HelpOpened(
        event_id=f"h-{before}-{attempt}",
        ts=T0 + timedelta(seconds=1),
        course_id=COURSE,
        session_id="s",
        item_id="q-a1",
        item_revision=1,
        level="cue",
        before_commit=before,
        attempt_id=attempt,
        **extra,
    )


def test_help_phase_is_checked_against_the_log(tmp_path: Path) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    with pytest.raises(EventRejectedError, match="before_commit=False"):
        log.append(_help(False))
    with pytest.raises(EventRejectedError, match="must name its open attempt"):
        log.append(_help(False, attempt=None))
    log.append(_help(True))
    log.append(_commit())
    with pytest.raises(EventRejectedError, match="before_commit=True"):
        log.append(_help(True).model_copy(update={"event_id": "h-late"}))
    with pytest.raises(EventRejectedError, match="confidence rating first"):
        log.append(_help(False))
    log.append(_event(ConfidenceRated, "r1", confidence=3))
    assert log.append(_help(False)).created


def _event(cls, event_id: str, attempt: str = "a1", **fields):
    base = dict(event_id=event_id, ts=T0, course_id=COURSE, session_id="s", attempt_id=attempt)
    return cls(**base, item_id=f"q-{attempt}", item_revision=1, **fields)


def test_reveal_waits_for_confidence_and_confidence_precedes_feedback(tmp_path: Path) -> None:
    log = _issued_log(tmp_path / "events.jsonl")
    log.append(_commit())
    with pytest.raises(EventRejectedError, match="confidence rating first"):
        log.append(_event(ReferenceRevealed, "v1"))
    log.append(_event(ConfidenceRated, "r1", confidence=2))
    log.append(_event(ReferenceRevealed, "v1"))
    with pytest.raises(EventRejectedError, match="after feedback"):
        log.append(_event(ConfidenceRated, "r2", confidence=4))


def test_set_and_paper_attempts_follow_their_own_rules(tmp_path: Path) -> None:
    log = EventLog(tmp_path / "events.jsonl")
    log.append(_issue().model_copy(update={"mode": "worksheet", "paper": True}))
    log.append(_commit())
    log.append(_event(ReferenceRevealed, "v1"))  # sets rate optionally
    with pytest.raises(EventRejectedError, match="cannot skip"):
        log.append(_event(SelfMarkSkipped, "k1"))


def test_legacy_critical_severity_reads_as_conceptual() -> None:
    fields = _graded(1.0) | {"error_severity": "critical", "named_error": "x"}
    assert Graded(**fields).error_severity == "conceptual"


def test_sibling_worked_example_must_name_its_source() -> None:
    with pytest.raises(ValidationError, match="source item"):
        HelpOpened(
            event_id="h",
            ts=T0,
            course_id=COURSE,
            session_id="s",
            level="sibling_worked_example",
            before_commit=True,
            attempt_id="a1",
        )


def test_reading_a_missing_log_creates_nothing(tmp_path: Path) -> None:
    assert EventLog(tmp_path / "course" / "events.jsonl").read() == []
    assert not (tmp_path / "course").exists()
