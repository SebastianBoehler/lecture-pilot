"""Property-style checks of replay over seeded random event streams."""

from __future__ import annotations

import random
from datetime import timedelta

import pytest

from lecturepilot.study.replay import replay
from study_test_helpers import T0, Stream, concept, item, knowledge

ITEMS = ["p1", "p2", "p3", "q1", "q2"]
HELP = [None, None, None, "cue", "worked_step", "sibling_worked_example"]


def _kb():
    return knowledge(
        [concept("a"), concept("b", prerequisites=["a"])],
        [
            item("p1", ["a"], family="fa", criteria=("k1", "k2")),
            item("p2", ["a"], family="fa", criteria=("k1", "k2")),
            item(
                "p3", ["a"], family="fa2", form="mcq", choices=_choices(), private={"mcq_key": "x"}
            ),
            item("q1", ["b"], family="fb"),
            item("q2", ["a", "b"], family="fb"),
        ],
    )


def _choices():
    from lecturepilot.study.knowledge import McqChoice

    return [McqChoice(id="x", text="X"), McqChoice(id="y", text="Y")]


def _random_stream(seed: int) -> Stream:
    rng = random.Random(seed)
    stream = Stream()
    ts = T0
    for n in range(rng.randint(1, 14)):
        ts += timedelta(hours=rng.choice([1, 5, 23, 25, 49]))
        iid = rng.choice(ITEMS)
        criteria = ("k1", "k2") if iid in ("p1", "p2") else ("k1",)
        met = tuple(c for c in criteria if rng.random() < 0.6)
        unmet = tuple(c for c in criteria if c not in met)
        stream.attempt(
            f"t{n}",
            iid,
            ts,
            met=met,
            unmet=unmet,
            help_level=rng.choice(HELP),
            help_source=rng.choice(ITEMS),
            confidence=rng.choice([None, 1, 2, 3, 4]),
            uncertain=rng.random() < 0.15,
            could_not_start=rng.random() < 0.1,
        )
    return stream


SEEDS = list(range(40))


@pytest.mark.parametrize("seed", SEEDS)
def test_replay_is_deterministic_and_order_independent(seed: int) -> None:
    stream = _random_stream(seed)
    now = T0 + timedelta(days=60)
    first = replay(stream.events, _kb(), now)
    again = replay(list(stream.events), _kb(), now)
    shuffled = list(stream.events)
    random.Random(seed + 1000).shuffle(shuffled)
    assert first == again
    # Timestamps within one stream are distinct per attempt step, so log order is irrelevant.
    assert replay(shuffled, _kb(), now).concepts == first.concepts


@pytest.mark.parametrize("seed", SEEDS)
def test_independent_states_always_rest_on_fresh_unaided_verified_passes(seed: int) -> None:
    state = replay(_random_stream(seed).events, _kb(), T0 + timedelta(days=60))
    for track in [
        *state.concepts.values(),
        *(t for f in state.criteria.values() for t in f.values()),
    ]:
        independent = [o for o in track.history if o.passed and o.fresh and not o.assisted]
        if track.state in ("independent_once", "demonstrated_after_delay"):
            assert independent, track
        if track.state == "demonstrated_after_delay":
            assert len({o.item_id for o in independent}) >= 2
            assert any(o.applied for o in independent)
        assert all(
            state.attempt(o.attempt_id).outcome in ("passed", "partial", "failed")
            for o in track.history
        )


@pytest.mark.parametrize("seed", SEEDS[:15])
def test_replay_as_of_a_prefix_only_sees_that_prefix(seed: int) -> None:
    stream = _random_stream(seed)
    cut = stream.events[len(stream.events) // 2].ts
    prefix = [e for e in stream.events if e.ts <= cut]
    assert replay(stream.events, _kb(), cut) == replay(prefix, _kb(), cut)
