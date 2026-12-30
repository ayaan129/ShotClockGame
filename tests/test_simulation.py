"""
Tests for the dice-rolling layer. Every test uses a seeded rng so it repeats.
Tests that check odds run many trials and use generous margins.
"""

import random

from engine import simulation
from engine.models import DefenseType, PlayType, ShotType
from tests.fixtures import LOS_ANGELES, HOUSTON

TRIALS = 5000


def test_seconds_stay_in_range():
    rng = random.Random(42)
    for play, (low, high) in simulation.CLOCK_USAGE.items():
        for _ in range(200):
            assert low <= simulation.seconds_for_play(play, rng) <= high


def test_same_seed_same_result():
    a = simulation.resolve_user_possession(HOUSTON, LOS_ANGELES, PlayType.ISOLATION, ShotType.THREE, False, random.Random(42))
    b = simulation.resolve_user_possession(HOUSTON, LOS_ANGELES, PlayType.ISOLATION, ShotType.THREE, False, random.Random(42))
    assert a == b


def test_points_match_the_outcome():
    rng = random.Random(42)
    for _ in range(500):
        r = simulation.resolve_user_possession(HOUSTON, LOS_ANGELES, PlayType.PICK_AND_ROLL, ShotType.THREE, False, rng)
        if r.turnover:
            assert r.points == 0
        else:
            assert r.points in (0, 3)


def test_pressure_causes_more_turnovers():
    def turnovers(defense):
        rng = random.Random(42)
        return sum(
            simulation.resolve_opponent_possession(LOS_ANGELES, HOUSTON, defense, True, rng).turnover
            for _ in range(TRIALS)
        )
    assert turnovers(DefenseType.MAN_PRESSURE) > turnovers(DefenseType.ZONE)


def test_make_rate_is_close_to_the_odds():
    rng = random.Random(42)
    results = [
        simulation.resolve_user_possession(HOUSTON, LOS_ANGELES, PlayType.RUN_A_SET, ShotType.TWO, False, rng)
        for _ in range(TRIALS)
    ]
    shots = [r for r in results if not r.turnover]
    make_rate = sum(r.points > 0 for r in shots) / len(shots)
    from engine.probability import shot_probability
    expected = shot_probability(HOUSTON, LOS_ANGELES, PlayType.RUN_A_SET, ShotType.TWO)
    assert abs(make_rate - expected) < 0.03


def test_ai_shoots_threes_when_down_three_late():
    rng = random.Random(42)
    for _ in range(200):
        _, shot = simulation.choose_opponent_play(LOS_ANGELES, HOUSTON, True, -3, 20, rng)
        assert shot == ShotType.THREE


def test_ai_picks_its_best_option_when_fully_predictable(monkeypatch):
    monkeypatch.setattr(simulation, "AI_PREDICTABILITY", 1.0)
    best = max(
        ((p, s) for p in PlayType for s in ShotType),
        key=lambda o: simulation.expected_points(LOS_ANGELES, HOUSTON, *o, True),
    )
    rng = random.Random(42)
    for _ in range(50):
        assert simulation.choose_opponent_play(LOS_ANGELES, HOUSTON, True, 0, 120, rng) == best


def test_ai_mixes_it_up():
    rng = random.Random(42)
    calls = {simulation.choose_opponent_play(LOS_ANGELES, HOUSTON, True, 0, 120, rng) for _ in range(200)}
    assert len(calls) > 1


def test_free_throws():
    rng = random.Random(42)
    for _ in range(200):
        r = simulation.resolve_free_throws(LOS_ANGELES, 2, rng)
        assert 0 <= r.points <= 2
        assert simulation.FREE_THROW_SECONDS[0] <= r.seconds_used <= simulation.FREE_THROW_SECONDS[1]


def test_catch_and_shoot_is_quick():
    rng = random.Random(42)
    low, high = simulation.CATCH_AND_SHOOT_SECONDS
    for _ in range(200):
        r = simulation.resolve_catch_and_shoot(HOUSTON, ShotType.THREE, False, rng)
        assert low <= r.seconds_used <= high
        assert r.points in (0, 3)


def test_steal_success_rate_is_one_in_four():
    rng = random.Random(42)
    steals = sum(simulation.resolve_steal_attempt(LOS_ANGELES, HOUSTON, rng.randrange(4), rng)[0].turnover
                 for _ in range(TRIALS))
    from engine.probability import STEAL_SUCCESS_RATE
    assert STEAL_SUCCESS_RATE == 0.25
    assert abs(steals / TRIALS - STEAL_SUCCESS_RATE) < 0.03
