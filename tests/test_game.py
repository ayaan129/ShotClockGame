"""
Tests for the game controller: clock, score, possession, situational actions, end.
"""

import random

import pytest

from engine import game as game_module
from engine.game import Game
from engine.models import DefenseType, PlayType, Scenario, ShotType, SituationalAction
from tests.fixtures import LOS_ANGELES, HOUSTON


def make_game(score_diff=-4, seconds_left=134, timeouts=2, has_ball=True, seed=42) -> Game:
    scenario = Scenario(
        user_team=HOUSTON,
        opponent=LOS_ANGELES,
        user_is_home=False,
        score_diff=score_diff,
        seconds_left=seconds_left,
        user_timeouts=timeouts,
        user_has_ball=has_ball,
    )
    return Game(scenario, random.Random(seed))


def play_randomly(g: Game, rng: random.Random) -> None:
    """Play a whole game with random choices."""
    while not g.state.is_over:
        if g.state.user_has_ball:
            g.play_offense(rng.choice(list(PlayType)), rng.choice(list(ShotType)))
        else:
            g.play_defense(rng.choice(list(DefenseType)))


def test_starting_state_matches_scenario():
    g = make_game(score_diff=-4)
    assert g.state.score_diff == -4
    assert g.state.seconds_left == 134
    assert g.state.user_timeouts == 2
    assert g.state.user_has_ball
    assert not g.state.is_over


def test_offense_uses_clock_and_flips_possession():
    g = make_game()
    line = g.play_offense(PlayType.ISOLATION, ShotType.TWO)
    assert g.state.seconds_left < 134
    assert not g.state.user_has_ball
    assert g.state.play_log == [line]


def test_wrong_side_is_rejected():
    g = make_game(has_ball=True)
    with pytest.raises(ValueError):
        g.play_defense(DefenseType.MAN_PRESSURE)


def test_full_games_end_cleanly():
    for seed in range(200):
        g = make_game(seed=seed)
        play_randomly(g, random.Random(seed))
        assert g.state.is_over
        assert g.state.seconds_left == 0
        assert g.result() in ("WIN", "LOSS")   # ties go to overtime


def test_no_actions_after_the_buzzer():
    g = make_game()
    play_randomly(g, random.Random(1))
    assert g.available_situational_actions() == []
    with pytest.raises(ValueError):
        g.play_offense(PlayType.ISOLATION, ShotType.TWO)


def test_result_before_the_end_is_an_error():
    with pytest.raises(ValueError):
        make_game().result()


def test_timeout_only_on_offense_with_timeouts_left():
    assert SituationalAction.TIMEOUT in make_game(has_ball=True).available_situational_actions()
    assert SituationalAction.TIMEOUT not in make_game(has_ball=False).available_situational_actions()
    assert SituationalAction.TIMEOUT not in make_game(timeouts=0).available_situational_actions()


def test_catch_and_shoot_only_after_a_timeout():
    g = make_game()
    assert SituationalAction.CATCH_AND_SHOOT not in g.available_situational_actions()
    with pytest.raises(ValueError):
        g.catch_and_shoot(ShotType.THREE)

    g.use_timeout()
    actions = g.available_situational_actions()
    assert g.state.user_timeouts == 1
    assert SituationalAction.CATCH_AND_SHOOT in actions
    assert SituationalAction.TIMEOUT not in actions   # no stacking


def test_catch_and_shoot_saves_clock():
    low, high = game_module.simulation.CATCH_AND_SHOOT_SECONDS
    for seed in range(50):
        g = make_game(seed=seed)
        g.use_timeout()
        line = g.catch_and_shoot(ShotType.THREE)
        assert low <= 134 - g.state.seconds_left <= high
        assert not g.state.user_has_ball
        assert "Inbounds" in line


def test_inbounds_play_is_lost_if_not_used():
    g = make_game()
    g.use_timeout()
    g.play_offense(PlayType.ISOLATION, ShotType.TWO)   # passed up the catch-and-shoot
    g.play_defense(DefenseType.MAN_PRESSURE)
    if not g.state.is_over:
        assert SituationalAction.CATCH_AND_SHOOT not in g.available_situational_actions()


def test_foul_only_when_trailing_late_on_defense():
    assert SituationalAction.FOUL in make_game(-2, 20, has_ball=False).available_situational_actions()
    assert SituationalAction.FOUL not in make_game(-2, 60, has_ball=False).available_situational_actions()
    assert SituationalAction.FOUL not in make_game(2, 20, has_ball=False).available_situational_actions()
    assert SituationalAction.FOUL not in make_game(-2, 20, has_ball=True).available_situational_actions()


def test_foul_gives_free_throws_then_the_ball():
    g = make_game(-2, 20, has_ball=False)
    opp_before = g.state.opp_score
    g.foul()
    assert 0 <= g.state.opp_score - opp_before <= 2
    assert g.state.user_has_ball
    assert g.state.seconds_left < 20


def test_hold_for_last_shot_uses_the_rest_of_the_clock():
    for seed in range(20):
        g = make_game(0, 20, has_ball=True, seed=seed)
        assert SituationalAction.HOLD_FOR_LAST_SHOT in g.available_situational_actions()
        g.hold_for_last_shot(PlayType.ISOLATION, ShotType.TWO)
        # a make wins it at the buzzer; a miss sends it to overtime
        assert (g.state.is_over and g.result() == "WIN") or g.state.period == 5


def test_hold_only_when_tied():
    assert SituationalAction.HOLD_FOR_LAST_SHOT not in make_game(-1, 20).available_situational_actions()
    assert SituationalAction.HOLD_FOR_LAST_SHOT not in make_game(2, 20).available_situational_actions()


def test_run_out_clock_only_when_ahead_inside_the_shot_clock():
    assert SituationalAction.RUN_OUT_CLOCK in make_game(2, 20).available_situational_actions()
    assert SituationalAction.RUN_OUT_CLOCK not in make_game(2, 40).available_situational_actions()
    assert SituationalAction.RUN_OUT_CLOCK not in make_game(0, 20).available_situational_actions()
    assert SituationalAction.RUN_OUT_CLOCK not in make_game(2, 20, has_ball=False).available_situational_actions()


def test_running_out_the_clock_wins_unless_fouled(monkeypatch):
    monkeypatch.setattr(game_module, "CPU_FOUL_RATE", 0)
    g = make_game(2, 20)
    line = g.run_out_clock()
    assert g.state.is_over and g.result() == "WIN"
    assert "dribbles out the clock" in line


def test_cpu_fouls_when_behind_late(monkeypatch):
    monkeypatch.setattr(game_module, "CPU_FOUL_RATE", 1)
    for action in (lambda g: g.run_out_clock(),
                   lambda g: g.play_offense(PlayType.ISOLATION, ShotType.THREE)):
        g = make_game(3, 20)
        user_before = g.state.user_score
        line = action(g)
        assert "fouls on purpose" in line
        assert 0 <= g.state.user_score - user_before <= 2
        assert not g.state.user_has_ball            # their ball after your free throws
        assert 0 < 20 - g.state.seconds_left <= 3


def test_cpu_does_not_foul_when_ahead_early_or_far_behind(monkeypatch):
    monkeypatch.setattr(game_module, "CPU_FOUL_RATE", 1)
    for diff, seconds in ((-2, 20), (0, 20), (3, 60), (7, 20)):
        g = make_game(diff, seconds)
        assert not g.cpu_may_foul()
        assert "fouls on purpose" not in g.play_offense(PlayType.ISOLATION, ShotType.TWO)


def test_steal_only_on_defense():
    assert SituationalAction.GO_FOR_STEAL in make_game(has_ball=False).available_situational_actions()
    assert SituationalAction.GO_FOR_STEAL not in make_game(has_ball=True).available_situational_actions()


def test_steal_is_a_guess_with_three_outcomes():
    kinds = set()
    for seed in range(200):
        g = make_game(has_ball=False, seed=seed)
        opp_before = g.state.opp_score
        g.go_for_steal(seed % 4)
        st = g.last_steal
        scored = g.state.opp_score - opp_before
        assert st.success == (st.picked == st.ball_handler)
        if st.kind == "steal":
            assert scored == 0
        elif st.kind == "three":
            assert scored == 3
        else:
            assert scored == 2 + st.free_throw_made
        assert g.state.user_has_ball   # either way, the user's ball next
        kinds.add(st.kind)
    assert kinds == {"steal", "three", "and_one"}


def test_steal_needs_a_real_player():
    with pytest.raises(ValueError):
        make_game(has_ball=False).go_for_steal(4)


def test_last_steal_clears_on_the_next_play():
    g = make_game(has_ball=False)
    g.go_for_steal(0)
    assert g.last_steal is not None
    if not g.state.is_over:
        g.play_offense(PlayType.ISOLATION, ShotType.TWO)
        assert g.last_steal is None



# -- Overtime -------------------------------------------------------------------

def force_miss(monkeypatch, seconds=10):
    """Make every user possession a miss that uses `seconds` of clock."""
    from engine.models import PossessionResult
    monkeypatch.setattr(
        game_module.simulation, "resolve_user_possession",
        lambda *a, **k: PossessionResult(0, seconds, "Forced miss."),
    )


def test_a_tie_at_the_buzzer_goes_to_overtime(monkeypatch):
    force_miss(monkeypatch)
    g = make_game(0, 5, timeouts=0, has_ball=True)
    g.play_offense(PlayType.ISOLATION, ShotType.TWO)
    s = g.state
    assert not s.is_over
    assert s.period == 5
    assert s.seconds_left == game_module.OVERTIME_SECONDS
    assert s.user_timeouts == game_module.OVERTIME_TIMEOUTS
    assert "Overtime" in s.play_log[-1]


def test_overtime_can_repeat(monkeypatch):
    force_miss(monkeypatch, seconds=200)
    g = make_game(0, 5, has_ball=True)
    g.play_offense(PlayType.ISOLATION, ShotType.TWO)   # end of regulation
    g.state.user_has_ball = True
    g.play_offense(PlayType.ISOLATION, ShotType.TWO)   # end of the 1st overtime
    assert g.state.period == 6
    assert "Double overtime" in g.state.play_log[-1]


def test_no_overtime_when_someone_leads(monkeypatch):
    force_miss(monkeypatch)
    g = make_game(-2, 5, has_ball=True)
    g.play_offense(PlayType.ISOLATION, ShotType.TWO)
    assert g.state.is_over
    assert g.state.period == 4
    assert g.result() == "LOSS"


def test_period_names():
    assert game_module.period_name(5) == "Overtime"
    assert game_module.period_name(6) == "Double overtime"
    assert game_module.period_name(8) == "4OT"


def test_shot_clock_violation_is_a_turnover():
    g = make_game(-2, 100)
    line = g.shot_clock_violation()
    assert "shot clock violation" in line
    assert not g.state.user_has_ball
    assert g.state.seconds_left == 100 - game_module.SHOT_CLOCK
    assert g.state.user_score == game_module.BASELINE_SCORE - 2   # no points


def test_shot_clock_violation_late_runs_out_the_game_clock():
    g = make_game(-2, 10)
    g.shot_clock_violation()
    assert g.state.seconds_left == 0 and g.state.is_over


def test_shot_clock_violation_only_on_offense():
    with pytest.raises(ValueError):
        make_game(has_ball=False).shot_clock_violation()


def test_offense_runs_off_the_real_decision_time(monkeypatch):
    monkeypatch.setattr(game_module, "CPU_FOUL_RATE", 0)
    for seconds in (1, 7, 24):
        g = make_game(-4, 134)
        g.play_offense(PlayType.ISOLATION, ShotType.TWO, seconds_used=seconds)
        assert g.state.seconds_left == 134 - seconds


def test_real_time_is_kept_within_one_shot_clock():
    g = make_game(-4, 134)
    g.play_offense(PlayType.RUN_A_SET, ShotType.TWO, seconds_used=99)
    assert g.state.seconds_left == 134 - game_module.SHOT_CLOCK


def test_catch_and_shoot_and_cpu_fouls_use_real_time_too(monkeypatch):
    g = make_game(-4, 134)
    g.use_timeout()
    g.catch_and_shoot(ShotType.THREE, seconds_used=3)
    assert g.state.seconds_left == 131
    monkeypatch.setattr(game_module, "CPU_FOUL_RATE", 1)
    g = make_game(3, 20)
    line = g.play_offense(PlayType.ISOLATION, ShotType.TWO, seconds_used=5)
    assert "fouls on purpose" in line and g.state.seconds_left == 15


def test_defense_time_is_still_simulated():
    g = make_game(-4, 134, has_ball=False)
    g.play_defense(DefenseType.ZONE)
    assert 0 < 134 - g.state.seconds_left <= 24
