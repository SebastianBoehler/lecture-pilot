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
