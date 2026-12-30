"""
The game controller: runs a full game from scenario to final buzzer.

Both front ends drive it: web/app.py (the browser) and cli.py (the terminal).
It never calls print() or input(), so it works for either. They handle I/O.

How one turn works:

  1. The front end asks what's allowed: available_situational_actions(),
     plus shot_chance() / shot_boosts() to label the shot buttons.
  2. The player picks, and the front end calls ONE action method:
       on offense:  play_offense, catch_and_shoot, hold_for_last_shot,
                    run_out_clock, use_timeout, shot_clock_violation
       on defense:  play_defense, go_for_steal, foul
  3. The action asks simulation.py to roll the possession, adds the points,
     and hands the result to _finish_possession(), which runs the clock,
     flips the ball, logs the line, and checks for the buzzer / overtime.
     (use_timeout is the exception: it doesn't end the possession.)

Every action returns the play-by-play line, which also lands in state.play_log.
"""

import random

from engine.models import (
    DefenseType,
    GameState,
    PlayType,
    PossessionResult,
    Scenario,
    ShotType,
    SituationalAction,
    StealOutcome,
)
from engine import probability, simulation

BASELINE_SCORE = 100        # opponent's starting score; only the difference matters
FOUL_MAX_SECONDS = 30       # fouling is offered when trailing inside this
SHOT_CLOCK = 24             # holding for the last shot is offered inside this
FOUL_FREE_THROWS = 2
# The CPU fouls on purpose when it's behind late, the same way the user can.
CPU_FOUL_MAX_SECONDS = 30
CPU_FOUL_MAX_DEFICIT = 6    # further behind than this, it gives up
CPU_FOUL_RATE = 0.8         # chance it fouls before each of your possessions
REGULATION_PERIOD = 4
OVERTIME_SECONDS = 90       # each overtime is 1:30
OVERTIME_TIMEOUTS = 2       # NBA rule: 2 per overtime; unused ones don't carry over


class Game:
    """One game in progress. Build it from a Scenario, then call actions."""

    def __init__(self, scenario: Scenario, rng: random.Random | None = None):
        self.scenario = scenario
        self.rng = rng or random.Random()
        self.state = GameState(
            user_score=BASELINE_SCORE + scenario.score_diff,
            opp_score=BASELINE_SCORE,
            seconds_left=scenario.seconds_left,
            user_timeouts=scenario.user_timeouts,
            user_has_ball=scenario.user_has_ball,
        )
        self.last_steal: StealOutcome | None = None   # set by go_for_steal, cleared by the next play

    # -- What can the player do right now? ---------------------------------

    def available_situational_actions(self) -> list[SituationalAction]:
        """Only show buttons that make sense right now (like blackjack's split)."""
        s = self.state
        if s.is_over:
            return []
        actions = []
        # A timeout sets up an inbounds play, so it only makes sense on offense,
        # and a second one before the inbound does nothing extra.
        if s.user_timeouts > 0 and s.user_has_ball and not s.inbounds_play_pending:
            actions.append(SituationalAction.TIMEOUT)
        if s.user_has_ball and s.inbounds_play_pending:
            actions.append(SituationalAction.CATCH_AND_SHOOT)
        if not s.user_has_ball:
            actions.append(SituationalAction.GO_FOR_STEAL)
        if not s.user_has_ball and s.score_diff < 0 and s.seconds_left <= FOUL_MAX_SECONDS:
            actions.append(SituationalAction.FOUL)
        # Inside the shot clock with the ball: ahead, dribble it out; tied, take the last shot.
        if s.user_has_ball and s.score_diff > 0 and s.seconds_left <= SHOT_CLOCK:
            actions.append(SituationalAction.RUN_OUT_CLOCK)
        if s.user_has_ball and s.score_diff == 0 and s.seconds_left <= SHOT_CLOCK:
            actions.append(SituationalAction.HOLD_FOR_LAST_SHOT)
        return actions

    def shot_boosts(self, play: PlayType | None, shot: ShotType) -> list[probability.Boost]:
        """Boosts the user would earn on this shot right now. play=None: catch-and-shoot."""
        sc, s = self.scenario, self.state
        return probability.user_shot_boosts(
            sc.user_team, sc.opponent, play, shot, sc.user_is_home, s.score_diff, s.seconds_left
        )

    def shot_chance(self, play: PlayType | None, shot: ShotType) -> float:
        """The user's make chance with boosts, as shown on the shot buttons."""
        sc, s = self.scenario, self.state
        return probability.user_shot_probability(
            sc.user_team, sc.opponent, play, shot, sc.user_is_home, s.score_diff, s.seconds_left
        )

    # -- Player actions ----------------------------------------------------

    def play_offense(self, play: PlayType, shot: ShotType, seconds_used: int | None = None) -> str:
        """The user runs a play and takes a shot.

        seconds_used: how long the player actually took on the shot clock; the
        game clock runs off exactly that. None (the terminal version) uses the
        play's simulated length instead."""
        self._require(user_has_ball=True)
        if self._cpu_fouls():
            return self._fouled(seconds_used)
        result = simulation.resolve_user_possession(
            self.scenario.user_team,
            self.scenario.opponent,
            play,
            shot,
            self.scenario.user_is_home,
            self.rng,
            shot_bonus=probability.boost_total(self.shot_boosts(play, shot)),
        )
        self._use_real_time(result, seconds_used)
        self.state.user_score += result.points
        return self._finish_possession(result)

    def catch_and_shoot(self, shot: ShotType, seconds_used: int | None = None) -> str:
        """The inbounds play after a timeout: a quick shot that saves clock."""
        self._require_action(SituationalAction.CATCH_AND_SHOOT)
        if self._cpu_fouls():
            return self._fouled(seconds_used)
        result = simulation.resolve_catch_and_shoot(
            self.scenario.user_team, shot, self.scenario.user_is_home, self.rng,
            shot_bonus=probability.boost_total(self.shot_boosts(None, shot)),
        )
        self._use_real_time(result, seconds_used)
        self.state.user_score += result.points
        return self._finish_possession(result)

    def play_defense(self, defense: DefenseType) -> str:
        """The opponent's possession. The user only picks the defense."""
        self._require(user_has_ball=False)
        result = simulation.resolve_opponent_possession(
            self.scenario.opponent,
            self.scenario.user_team,
            defense,
            not self.scenario.user_is_home,
            self.rng,
            opponent_score_diff=-self.state.score_diff,
            seconds_left=self.state.seconds_left,
        )
        self.state.opp_score += result.points
        return self._finish_possession(result)

    def hold_for_last_shot(self, play: PlayType, shot: ShotType) -> str:
        """Run the clock down and shoot at the buzzer. Ends the game."""
        self._require_action(SituationalAction.HOLD_FOR_LAST_SHOT)
        # The shot goes up at the buzzer, so judge clutch boosts at 0 seconds.
        result = simulation.resolve_user_possession(
            self.scenario.user_team,
            self.scenario.opponent,
            play,
            shot,
            self.scenario.user_is_home,
            self.rng,
            shot_bonus=probability.boost_total(self.shot_boosts(play, shot)),
        )
        result.seconds_used = self.state.seconds_left
        result.description = f"Holding for the last shot... {result.description}"
        self.state.user_score += result.points
        return self._finish_possession(result)

    def run_out_clock(self) -> str:
        """Ahead inside the shot clock: dribble it out. The CPU may foul instead."""
        self._require_action(SituationalAction.RUN_OUT_CLOCK)
        if self._cpu_fouls():
            return self._fouled()
        result = PossessionResult(
            0, self.state.seconds_left,
            f"{self.scenario.user_team.abbreviation} dribbles out the clock.",
        )
        return self._finish_possession(result)

    def shot_clock_violation(self) -> str:
        """The player ran out of time to call a play: a turnover, and the possession's
        shot clock (or what's left of the game clock) runs off."""
        self._require(user_has_ball=True)
        result = PossessionResult(
            0, min(SHOT_CLOCK, self.state.seconds_left),
            f"{self.scenario.user_team.abbreviation} shot clock violation! Turnover.",
            turnover=True,
        )
        return self._finish_possession(result)

    def go_for_steal(self, picked: int) -> str:
        """Guess which of the four players on the arc has the ball (0-3, left to
        right from behind the basket). Right: the user's ball. Wrong: they score."""
        self._require_action(SituationalAction.GO_FOR_STEAL)
        result, outcome = simulation.resolve_steal_attempt(
            self.scenario.opponent, self.scenario.user_team, picked, self.rng
        )
        self.state.opp_score += result.points
        line = self._finish_possession(result)
        self.last_steal = outcome
        return line

    def foul(self) -> str:
        """Opponent shoots free throws, then the user gets the ball."""
        self._require_action(SituationalAction.FOUL)
        result = simulation.resolve_free_throws(
            self.scenario.opponent, FOUL_FREE_THROWS, self.rng
        )
        result.description = f"Intentional foul. {result.description}"
        self.state.opp_score += result.points
        return self._finish_possession(result)

    def use_timeout(self) -> str:
        """Spend a timeout to set up an inbounds play with a catch-and-shoot option."""
        self._require_action(SituationalAction.TIMEOUT)
        self.state.user_timeouts -= 1
        self.state.inbounds_play_pending = True
        message = (f"{self.scenario.user_team.abbreviation} timeout. "
                   f"Setting up an inbounds play.")
        self.state.play_log.append(message)
        return message

    # -- Internals ---------------------------------------------------------

    # The CPU's intentional foul: checked at the start of each user possession.
    # The web app also uses cpu_may_foul() to warn the player before they pick.
    def cpu_may_foul(self) -> bool:
        """True when the CPU is behind late enough to foul you on your possession."""
        s = self.state
        return (s.user_has_ball and not s.is_over
                and 0 < s.score_diff <= CPU_FOUL_MAX_DEFICIT
                and s.seconds_left <= CPU_FOUL_MAX_SECONDS)

    def _cpu_fouls(self) -> bool:
        return self.cpu_may_foul() and self.rng.random() < CPU_FOUL_RATE

    @staticmethod
    def _use_real_time(result: PossessionResult, seconds_used: int | None) -> None:
        """Run off the time the player really took, kept within one shot clock."""
        if seconds_used is not None:
            result.seconds_used = max(1, min(SHOT_CLOCK, seconds_used))

    def _fouled(self, seconds_used: int | None = None) -> str:
        """The CPU fouls before your play: you shoot free throws, then it gets the ball."""
        result = simulation.resolve_free_throws(self.scenario.user_team, FOUL_FREE_THROWS, self.rng)
        self._use_real_time(result, seconds_used)
        result.description = (f"{self.scenario.opponent.abbreviation} fouls on purpose! "
                              f"{result.description}")
        self.state.user_score += result.points
        return self._finish_possession(result)

    def _finish_possession(self, result: PossessionResult) -> str:
        """Shared bookkeeping after any possession: clock, ball, log, buzzer."""
        self.last_steal = None
        self.state.seconds_left = max(0, self.state.seconds_left - result.seconds_used)
        self.state.user_has_ball = not self.state.user_has_ball
        self.state.inbounds_play_pending = False   # used or passed up, it's gone
        self.state.play_log.append(result.description)
        self._check_game_over()
        return result.description

    # Guards: raise ValueError for an illegal action, which the web app turns
    # into a 400 response and the CLI prints as a message.
    def _require(self, user_has_ball: bool) -> None:
        if self.state.is_over:
            raise ValueError("The game is over.")
        if self.state.user_has_ball != user_has_ball:
            side = "offense" if self.state.user_has_ball else "defense"
            raise ValueError(f"You're on {side} right now.")

    def _require_action(self, action: SituationalAction) -> None:
        if action not in self.available_situational_actions():
            raise ValueError(f"{action.value} isn't available right now.")

    # -- End of game -------------------------------------------------------

    def _check_game_over(self) -> None:
        """At the buzzer: a tie goes to overtime, anything else ends the game."""
        if self.state.seconds_left > 0:
            return
        if self.state.score_diff == 0:
            self._start_overtime()
        else:
            self.state.is_over = True

    def _start_overtime(self) -> None:
        """Reset the clock to 1:30, give 2 fresh timeouts, and jump ball for possession."""
        s = self.state
        ended = "regulation" if s.period == REGULATION_PERIOD else period_name(s.period)
        s.period += 1
        s.seconds_left = OVERTIME_SECONDS
        s.user_timeouts = OVERTIME_TIMEOUTS
        s.inbounds_play_pending = False
        s.user_has_ball = self.rng.random() < 0.5    # jump ball
        winner = self.scenario.user_team if s.user_has_ball else self.scenario.opponent
        s.play_log.append(
            f"Tied at the end of {ended}! {period_name(s.period)}: 1:30 on the clock. "
            f"{winner.abbreviation} wins the tip."
        )

    def result(self) -> str:
        """'WIN' or 'LOSS' once the game is over. (Ties go to overtime; 'PUSH' is a safety net.)"""
        if not self.state.is_over:
            raise ValueError("The game isn't over yet.")
        if self.state.score_diff > 0:
            return "WIN"
        if self.state.score_diff < 0:
            return "LOSS"
        return "PUSH"


def period_name(period: int) -> str:
    """4 -> '4th quarter', 5 -> 'Overtime', 6 -> 'Double overtime', 7 -> '3OT'..."""
    if period <= REGULATION_PERIOD:
        return f"{period}th quarter" if period == 4 else f"Quarter {period}"
    overtime = period - REGULATION_PERIOD
    return {1: "Overtime", 2: "Double overtime", 3: "Triple overtime"}.get(overtime, f"{overtime}OT")
