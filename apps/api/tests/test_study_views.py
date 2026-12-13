from __future__ import annotations

from datetime import timedelta

from lecturepilot.study.events import CorrectionSubmitted, HelpOpened
from lecturepilot.study.replay import replay
from lecturepilot.study.views import derive_views
from study_test_helpers import T0, Stream, concept, item, knowledge

DAY = timedelta(days=1)
NOW = T0 + 20 * DAY


def _kb():
    return knowledge(
        [concept("a", 3.0), concept("b", 1.0), concept("c", 0.0, weight_basis="unknown")],
        [
            item("p1", ["a"], family="fa"),
            item("p2", ["a"], family="fa"),
            item("q1", ["b"], family="fb"),
            item("q2", ["b"], family="fb"),
        ],
    )


def _views(stream: Stream):
    kb = _kb()
    return derive_views(replay(stream.events, kb, NOW), kb)


def test_calibration_counts_per_confidence_level() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, confidence=4)
    s.attempt("t2", "q1", T0 + DAY, confidence=4, met=(), unmet=("k1",))
    s.attempt("t3", "p2", T0 + 2 * DAY, confidence=4, uncertain=True)
    s.attempt("t4", "q2", T0 + 3 * DAY, confidence=1)
    calibration = {row.confidence: row for row in _views(s).calibration}
    assert sorted(calibration) == [1, 2, 3, 4]
    high = calibration[4]
    assert (high.rated, high.verified, high.full_credit, high.unverified) == (3, 2, 1, 1)
    assert high.summary == "1 of 2 verified answers at confidence 4 earned full credit"
    assert calibration[1].full_credit == 1
    assert calibration[2].rated == 0


def test_offloading_counts_help_before_commit() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, help_level="solution")
    s.attempt("t2", "p2", T0 + DAY, help_level="worked_step")
    s.attempt("t3", "q1", T0 + 2 * DAY, help_level="cue")
    s.attempt("t4", "q2", T0 + 3 * DAY)
    s.add(HelpOpened, T0 + 4 * DAY, "q2", 1, level="tutor", before_commit=False, attempt_id="t4")
    off = _views(s).offloading
    assert off.attempts_committed == 4
    assert off.unaided_attempts == 1
    assert off.assisted_attempts == 3
    assert off.solution_or_worked_step_before_attempt == 2
    assert off.before_commit_by_level == {"cue": 1, "solution": 1, "worked_step": 1}
    assert off.after_commit_by_level == {"tutor": 1}


def test_error_log_lists_named_errors_with_links() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0, met=(), unmet=("k1",), named_error="dropped minus sign")
    s.add(CorrectionSubmitted, T0 + timedelta(minutes=9), "p1", 1, attempt_id="t1", success=True)
    s.attempt("t2", "q1", T0 + DAY, met=(), unmet=("k1",), uncertain=True, named_error="unit")
    log = _views(s).error_log
    assert [(e.attempt_id, e.named_error, e.verified) for e in log] == [
        ("t2", "unit", False),
        ("t1", "dropped minus sign", True),
    ]
    assert log[1].item_id == "p1" and log[1].concept_ids == ["a"]
    assert log[1].corrected is True


def test_coverage_by_exam_weight_is_observed_only() -> None:
    s = Stream()
    s.attempt("t1", "p1", T0)
    s.attempt("t2", "q1", T0 + DAY, help_level="cue")
    coverage = _views(s).coverage
    assert coverage.total_weight == 4.0
    assert coverage.weight_with_independent_pass == 3.0
    assert coverage.weight_with_any_pass == 4.0
    assert coverage.weight_demonstrated == 0.0
    assert coverage.weight_untested == 0.0
    assert [c.concept_id for c in coverage.untested_concepts] == ["c"]
    assert coverage.unknown_weight_concepts == ["c"]
    row = {c.concept_id: c for c in coverage.concepts}
    assert row["a"].state == "independent_once" and row["a"].weight_share == 0.75
    assert row["a"].item_count == 2
    assert not hasattr(coverage, "readiness")
