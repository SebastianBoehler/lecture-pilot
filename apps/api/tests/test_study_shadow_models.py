from __future__ import annotations

import inspect
import math
from datetime import timedelta
from pathlib import Path

import pytest

from lecturepilot.study import replay as replay_module
from lecturepilot.study.replay import replay
from lecturepilot.study.shadow_models import shadow_models
from study_test_helpers import T0, Stream, concept, item, knowledge

DAY = timedelta(days=1)
NOW = T0 + 10 * DAY


def _kb():
    return knowledge(
        [concept("a"), concept("b")],
        [
            item("p1", ["a"], family="fa"),
            item("p2", ["a"], family="fa"),
            item("p3", ["a"], family="fa"),
            item("q1", ["b"], family="fb"),
        ],
    )


def _stream() -> Stream:
    s = Stream()
    s.attempt("t1", "p1", T0)
    s.attempt("t2", "p2", T0 + 3 * DAY, met=(), unmet=("k1",))
    s.attempt("t3", "p3", T0 + 4 * DAY, help_level="cue")
    s.attempt("t4", "q1", T0 + 5 * DAY, uncertain=True)
    return s


def test_fsrs_retrievability_per_family_and_logged_predictions() -> None:
    report = shadow_models(replay(_stream().events, _kb(), NOW), NOW)
    assert set(report.fsrs_retrievability) == {"fa"}  # fb has no verified attempt
    assert 0.0 < report.fsrs_retrievability["fa"] < 1.0
    fsrs = [p for p in report.predictions if p.model == "fsrs"]
    assert [(p.attempt_id, p.outcome) for p in fsrs] == [("t2", 0), ("t3", 0)]
    assert all(0.0 < p.p <= 1.0 for p in fsrs)
    assert report.log_loss["fsrs"] is not None and report.log_loss["fsrs"] > 0


def test_elo_uses_fresh_unaided_verified_attempts_only() -> None:
    report = shadow_models(replay(_stream().events, _kb(), NOW), NOW)
    elo = [p for p in report.predictions if p.model == "elo"]
    assert [p.attempt_id for p in elo] == ["t1", "t2"]
    assert elo[0].p == pytest.approx(0.5)
    assert report.elo_b["p1"] < 0 < report.elo_b["p2"]
    assert report.elo_theta["a"] == pytest.approx(0.2 - 0.4 / (1 + math.exp(-0.2)))
    assert "q1" not in report.elo_b


def test_shadow_models_are_deterministic() -> None:
    state = replay(_stream().events, _kb(), NOW)
    assert shadow_models(state, NOW) == shadow_models(state, NOW)


def test_empty_state_has_no_log_loss() -> None:
    report = shadow_models(replay([], _kb(), NOW), NOW)
    assert report.predictions == [] and report.log_loss == {"fsrs": None, "elo": None}


def test_shadow_models_never_feed_states() -> None:
    source = Path(inspect.getfile(replay_module)).read_text(encoding="utf-8")
    assert "shadow" not in source


def test_shadow_models_never_feed_planning() -> None:
    from lecturepilot.study import planner

    package = Path(inspect.getfile(planner)).parent
    for path in sorted(package.glob("plan*.py")):
        assert "shadow" not in path.read_text(encoding="utf-8").replace(
            "shadow models never enter here", ""
        ), path


def _late_grade_stream() -> Stream:
    """A committed ungraded on day 1, sibling B passed on day 2, A graded correct on day 3."""
    from lecturepilot.study.events import ItemIssued

    s = Stream()
    s.attempt("tA", "p1", T0, met=None)
    s.attempt("tB", "p2", T0 + DAY)
    s.grade("tA", "p1", T0 + 2 * DAY, ("k1",))
    s.add(ItemIssued, T0 + 3 * DAY, "p3", 1, attempt_id="tC", mode="review")
    s.attempt("tD", "q1", T0 + 4 * DAY)
    return s


def test_predictions_never_use_verdicts_that_arrived_after_the_commit() -> None:
    report = shadow_models(replay(_late_grade_stream().events, _kb(), NOW), NOW)
    b_elo = next(p for p in report.predictions if p.model == "elo" and p.attempt_id == "tB")
    assert b_elo.p == pytest.approx(0.5)  # A's verdict was unknown when B was committed
    assert not [p for p in report.predictions if p.model == "fsrs" and p.attempt_id == "tB"]
    assert report.elo_theta["a"] != 0  # A's late verdict still updates later predictions


@pytest.mark.parametrize("cut_days", [1.5, 2.5, 3.5, 9])
def test_prediction_probabilities_are_prefix_invariant(cut_days: float) -> None:
    from lecturepilot.study.events import GradeDisputed

    stream = _late_grade_stream()
    stream.add(GradeDisputed, T0 + 5 * DAY, "p1", 1, attempt_id="tA")
    full = shadow_models(replay(stream.events, _kb(), NOW), NOW)
    cut = T0 + timedelta(days=cut_days)
    prefix = shadow_models(replay(stream.events, _kb(), cut), cut)
    probabilities = {(p.model, p.attempt_id): p.p for p in full.predictions}
    for prediction in prefix.predictions:
        key = (prediction.model, prediction.attempt_id)
        if key in probabilities:
            assert probabilities[key] == pytest.approx(prediction.p)


def test_later_dispute_reverses_an_elo_update_prospectively() -> None:
    from lecturepilot.study.events import GradeDisputed

    stream = _late_grade_stream()
    before = shadow_models(replay(stream.events, _kb(), NOW), NOW).elo_theta["a"]
    stream.add(GradeDisputed, T0 + 5 * DAY, "p1", 1, attempt_id="tA")
    after = shadow_models(replay(stream.events, _kb(), NOW), NOW)
    assert after.elo_theta["a"] != pytest.approx(before)
    assert "tA" not in {p.attempt_id for p in after.predictions}


def test_assisted_predictions_are_flagged() -> None:
    report = shadow_models(replay(_stream().events, _kb(), NOW), NOW)
    assisted = {p.attempt_id for p in report.predictions if p.assisted}
    assert assisted == {"t3"}
