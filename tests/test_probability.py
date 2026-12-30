"""
Tests describe how the engine SHOULD behave. They fail until you write the code.
Run with:  pytest

Write the function, run the tests, fix until green. Add your own as you go.
"""

import pytest

from engine import probability
from engine.models import DefenseType, MatchupTag, PlayType, ShotType
from tests.fixtures import LOS_ANGELES, HOUSTON


def test_shot_probability_stays_in_range():
    for play in PlayType:
        for shot in ShotType:
            p = probability.shot_probability(HOUSTON, LOS_ANGELES, play, shot)
            assert 0.05 <= p <= 0.95


def test_two_is_more_likely_than_three():
    p2 = probability.shot_probability(HOUSTON, LOS_ANGELES, PlayType.PICK_AND_ROLL, ShotType.TWO)
    p3 = probability.shot_probability(HOUSTON, LOS_ANGELES, PlayType.PICK_AND_ROLL, ShotType.THREE)
    assert p2 > p3


def test_home_court_helps():
    away = probability.shot_probability(HOUSTON, LOS_ANGELES, PlayType.ISOLATION, ShotType.TWO, offense_is_home=False)
    home = probability.shot_probability(HOUSTON, LOS_ANGELES, PlayType.ISOLATION, ShotType.TWO, offense_is_home=True)
    assert home > away


def test_zone_lowers_twos_and_raises_threes():
    base2 = probability.shot_probability(LOS_ANGELES, HOUSTON, PlayType.ISOLATION, ShotType.TWO)
    base3 = probability.shot_probability(LOS_ANGELES, HOUSTON, PlayType.ISOLATION, ShotType.THREE)
    paint2 = probability.shot_probability(LOS_ANGELES, HOUSTON, PlayType.ISOLATION, ShotType.TWO, DefenseType.ZONE)
    paint3 = probability.shot_probability(LOS_ANGELES, HOUSTON, PlayType.ISOLATION, ShotType.THREE, DefenseType.ZONE)
    assert paint2 < base2
    assert paint3 > base3


def test_bad_defense_is_tagged_as_weakness():
    # Los Angeles allow 0.97 PPP on isolation vs league 0.92, so Houston isos should look good.
    assert probability.matchup_tag(HOUSTON, LOS_ANGELES, PlayType.ISOLATION) == MatchupTag.WEAKNESS


def test_pressure_increases_turnovers():
    normal = probability.turnover_probability(PlayType.ISOLATION)
    pressured = probability.turnover_probability(PlayType.ISOLATION, DefenseType.MAN_PRESSURE)
    assert pressured > normal


def test_catch_and_shoot_beats_base_percentage():
    away = probability.catch_and_shoot_probability(HOUSTON, ShotType.THREE)
    home = probability.catch_and_shoot_probability(HOUSTON, ShotType.THREE, shooter_is_home=True)
    assert away == pytest.approx(HOUSTON.three_pt_pct + probability.CATCH_AND_SHOOT_BONUS)
    assert home > away


# -- Player boosts -------------------------------------------------------------

Boost = probability.Boost


def boosts(play, shot, score_diff=0, seconds_left=120):
    return probability.user_shot_boosts(HOUSTON, LOS_ANGELES, play, shot, False, score_diff, seconds_left)


def test_attacking_a_weakness_earns_a_boost():
    assert Boost.WEAKNESS in boosts(PlayType.ISOLATION, ShotType.TWO)        # LOS_ANGELES leak isolations
    assert Boost.WEAKNESS not in boosts(PlayType.PICK_AND_ROLL, ShotType.TWO)


def test_catch_and_shoot_never_gets_the_weakness_boost():
    assert Boost.WEAKNESS not in boosts(None, ShotType.THREE)


def test_good_look_means_above_league_average_before_boosts():
    for play in PlayType:
        for shot in ShotType:
            before = probability.shot_probability(HOUSTON, LOS_ANGELES, play, shot)
            earned = Boost.GOOD_LOOK in boosts(play, shot)
            assert earned == (before > probability.LEAGUE_AVG_SHOOTING[shot])


def test_clutch_three_only_when_trailing_late():
    late = probability.CLUTCH_SECONDS
    assert Boost.CLUTCH_THREE in boosts(PlayType.ISOLATION, ShotType.THREE, -3, late)
    assert Boost.CLUTCH_THREE in boosts(PlayType.ISOLATION, ShotType.THREE, -probability.CLUTCH_MAX_DEFICIT, late)
    assert Boost.CLUTCH_THREE not in boosts(PlayType.ISOLATION, ShotType.TWO, -3, late)       # 3s only
    assert Boost.CLUTCH_THREE not in boosts(PlayType.ISOLATION, ShotType.THREE, -3, late + 1)  # too early
    assert Boost.CLUTCH_THREE not in boosts(PlayType.ISOLATION, ShotType.THREE, 0, late)       # not trailing
    assert Boost.CLUTCH_THREE not in boosts(
        PlayType.ISOLATION, ShotType.THREE, -probability.CLUTCH_MAX_DEFICIT - 1, late)


def test_boosts_raise_the_users_chance():
    base = probability.shot_probability(HOUSTON, LOS_ANGELES, PlayType.ISOLATION, ShotType.TWO)
    boosted = probability.user_shot_probability(HOUSTON, LOS_ANGELES, PlayType.ISOLATION, ShotType.TWO)
    assert boosted == pytest.approx(base + probability.boost_total(boosts(PlayType.ISOLATION, ShotType.TWO)))


def test_boosted_threes_are_capped():
    p = probability.user_shot_probability(HOUSTON, LOS_ANGELES, PlayType.ISOLATION, ShotType.THREE,
                                          True, score_diff=-3, seconds_left=10)
    assert p <= probability.MAX_USER_THREE_PCT
