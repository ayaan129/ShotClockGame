"""
The dice-rolling layer: resolves one possession at a time.

This is where randomness lives. Every function takes an `rng` (a random.Random)
instead of using the global `random` module. That lets you:
  - pass a seeded rng in tests so results are repeatable
  - later, seed the daily scenario so everyone gets the same setup
"""

import random

from engine.models import (
    DefenseType,
    PlayType,
    PossessionResult,
    ShotType,
    Team,
)
from engine import probability

# Seconds each play type uses, as (min, max). Tune these.
CLOCK_USAGE = {
    PlayType.ISOLATION: (6, 10),
    PlayType.PICK_AND_ROLL: (9, 14),
    PlayType.RUN_A_SET: (14, 20),
}

PLAY_NAMES = {
    PlayType.ISOLATION: "Isolation",
    PlayType.PICK_AND_ROLL: "Pick-and-roll",
    PlayType.RUN_A_SET: "Set play",
}

SHOT_NAMES = {
    ShotType.TWO: "2-pointer",
    ShotType.THREE: "3-pointer",
}

# Opponent AI tuning.
AI_PREDICTABILITY = 0.7     # chance it runs its best option; otherwise it picks at random
LATE_GAME_SECONDS = 30      # when trailing by 3+ inside this, it only shoots 3s

FREE_THROW_SECONDS = (2, 3)
CATCH_AND_SHOOT_SECONDS = (2, 4)
STEAL_SECONDS = (2, 5)
STEAL_MISS_POINTS = 2       # a beaten gamble leaves an uncontested layup


def seconds_for_play(play: PlayType, rng: random.Random) -> int:
    """A random number of seconds within CLOCK_USAGE for this play."""
    low, high = CLOCK_USAGE[play]
    return rng.randint(low, high)


def _resolve_possession(
    offense: Team,
    defense: Team,
    play: PlayType,
    shot: ShotType,
    defense_choice: DefenseType | None,
    offense_is_home: bool,
    rng: random.Random,
) -> PossessionResult:
    """Shared by both teams: roll the clock, then a turnover, then the shot."""
    return _roll_possession(
        label=f"{offense.abbreviation} {PLAY_NAMES[play]}",
        seconds=seconds_for_play(play, rng),
        turnover_pct=probability.turnover_probability(play, defense_choice),
        make_pct=probability.shot_probability(
            offense, defense, play, shot, defense_choice, offense_is_home
        ),
        shot=shot,
        rng=rng,
    )


def _roll_possession(
    label: str,
    seconds: int,
    turnover_pct: float,
    make_pct: float,
    shot: ShotType,
    rng: random.Random,
) -> PossessionResult:
    """The dice: a turnover roll, then a shot roll, turned into a PossessionResult."""
    if rng.random() < turnover_pct:
        return PossessionResult(0, seconds, f"{label} → stripped! Turnover.", turnover=True)
    if rng.random() < make_pct:
        return PossessionResult(
            shot.value, seconds, f"{label} → {SHOT_NAMES[shot]}... GOOD! (+{shot.value})"
        )
    return PossessionResult(0, seconds, f"{label} → {SHOT_NAMES[shot]}... no good.")


def resolve_user_possession(
    user_team: Team,
    opponent: Team,
    play: PlayType,
    shot: ShotType,
    user_is_home: bool,
    rng: random.Random,
    shot_bonus: float = 0.0,
) -> PossessionResult:
    """The user has the ball and picked a play + shot. shot_bonus is from player boosts."""
    return _roll_possession(
        label=f"{user_team.abbreviation} {PLAY_NAMES[play]}",
        seconds=seconds_for_play(play, rng),
        turnover_pct=probability.turnover_probability(play),
        make_pct=probability.clamp(
            probability.shot_probability(user_team, opponent, play, shot, None, user_is_home)
            + shot_bonus,
            shot,
        ),
        shot=shot,
        rng=rng,
    )


def resolve_catch_and_shoot(
    user_team: Team,
    shot: ShotType,
    user_is_home: bool,
    rng: random.Random,
    shot_bonus: float = 0.0,
) -> PossessionResult:
    """An inbounds play after a timeout: a quick catch-and-shoot that saves clock."""
    return _roll_possession(
        label=f"{user_team.abbreviation} Inbounds",
        seconds=rng.randint(*CATCH_AND_SHOOT_SECONDS),
        turnover_pct=probability.CATCH_AND_SHOOT_TURNOVER_RATE,
        make_pct=probability.clamp(
            probability.catch_and_shoot_probability(user_team, shot, user_is_home) + shot_bonus,
            shot,
        ),
        shot=shot,
        rng=rng,
    )


# ---------------------------------------------------------------------------
# Opponent AI
# ---------------------------------------------------------------------------

def expected_points(
    offense: Team, defense: Team, play: PlayType, shot: ShotType, offense_is_home: bool
) -> float:
    """Average points this play + shot produces, counting turnovers as 0."""
    make_pct = probability.shot_probability(offense, defense, play, shot, None, offense_is_home)
    shot_chance = 1 - probability.turnover_probability(play)
    return shot_chance * make_pct * shot.value


def choose_opponent_play(
    opponent: Team,
    user_team: Team,
    opponent_is_home: bool,
    opponent_score_diff: int,
    seconds_left: int,
    rng: random.Random,
) -> tuple[PlayType, ShotType]:
    """
    The opponent's play call. It does NOT see the user's defense, the same way
    a coach calls a play before seeing the scheme. That's what makes the user's
    defense choice a read instead of a guaranteed loss.
    """
    shots = list(ShotType)
    if opponent_score_diff <= -3 and seconds_left <= LATE_GAME_SECONDS:
        shots = [ShotType.THREE]

    options = [(play, shot) for play in PlayType for shot in shots]
    if rng.random() < AI_PREDICTABILITY:
        return max(
            options,
            key=lambda option: expected_points(opponent, user_team, *option, opponent_is_home),
        )
    return rng.choice(options)


def resolve_opponent_possession(
    opponent: Team,
    user_team: Team,
    defense_choice: DefenseType,
    opponent_is_home: bool,
    rng: random.Random,
    opponent_score_diff: int = 0,
    seconds_left: int = 180,
) -> PossessionResult:
    """
    The opponent has the ball. The user only picked a defense.

    opponent_score_diff is from the opponent's side: -3 means they trail by 3.
    """
    play, shot = choose_opponent_play(
        opponent, user_team, opponent_is_home, opponent_score_diff, seconds_left, rng
    )
    return _resolve_possession(
        opponent, user_team, play, shot, defense_choice, opponent_is_home, rng
    )


def resolve_steal_attempt(
    opponent: Team, user_team: Team, rng: random.Random
) -> PossessionResult:
    """
    The user gambles for a steal on the opponent's possession.
    Success: a turnover, the user gets the ball. Miss: the opponent scores for sure.
    """
    seconds = rng.randint(*STEAL_SECONDS)
    label = f"{user_team.abbreviation} gambles for the steal..."
    if rng.random() < probability.STEAL_SUCCESS_RATE:
        return PossessionResult(0, seconds, f"{label} GOT IT! Turnover.", turnover=True)
    return PossessionResult(
        STEAL_MISS_POINTS, seconds,
        f"{label} beaten! {opponent.abbreviation} uncontested layup. (+{STEAL_MISS_POINTS})",
    )


def resolve_free_throws(shooter: Team, attempts: int, rng: random.Random) -> PossessionResult:
    """Two shots after an intentional foul, by either side."""
    makes = sum(1 for _ in range(attempts) if rng.random() < shooter.ft_pct)
    seconds = rng.randint(*FREE_THROW_SECONDS)
    return PossessionResult(
        makes, seconds, f"{shooter.abbreviation} free throws: {makes} of {attempts}."
    )
