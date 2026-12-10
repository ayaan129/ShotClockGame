"""
Tests for scenario generation and the real-team data.
"""

import random
from datetime import date

from engine import scenarios
from engine.models import PlayType
from engine.teams import ALL_TEAMS, LEAGUE_AVG_PPP


def test_all_30_teams_load_with_sensible_numbers():
    assert len(ALL_TEAMS) == 30
    assert len({t.abbreviation for t in ALL_TEAMS}) == 30
    for t in ALL_TEAMS:
        assert 0.40 < t.two_pt_pct < 0.70
        assert 0.25 < t.three_pt_pct < 0.45
        assert 0.60 < t.ft_pct < 0.95
        for play in PlayType:
            assert 0.5 < t.offense_ppp[play] < 1.5
            assert 0.5 < t.defense_ppp_allowed[play] < 1.5
    assert set(LEAGUE_AVG_PPP) == set(PlayType)


def test_random_scenarios_stay_in_range():
    rng = random.Random(42)
    for _ in range(500):
        s = scenarios.random_scenario(rng)
        assert s.user_team is not s.opponent
        assert scenarios.SECONDS_RANGE[0] <= s.seconds_left <= scenarios.SECONDS_RANGE[1]
        assert scenarios.SCORE_DIFF_RANGE[0] <= s.score_diff <= scenarios.SCORE_DIFF_RANGE[1]
        assert scenarios.TIMEOUTS_RANGE[0] <= s.user_timeouts <= scenarios.TIMEOUTS_RANGE[1]


def test_random_scenarios_vary():
    rng = random.Random(42)
    matchups = {(s.user_team.abbreviation, s.opponent.abbreviation)
                for s in (scenarios.random_scenario(rng) for _ in range(50))}
    assert len(matchups) > 30


def test_daily_scenario_is_the_same_all_day():
    day = date(2026, 12, 10)
    assert scenarios.daily_scenario(day) == scenarios.daily_scenario(day)


def test_daily_scenario_changes_by_day():
    days = [date(2026, 12, d) for d in range(1, 11)]
    assert len({str(scenarios.daily_scenario(d)) for d in days}) > 1
