"""
The math layer: turns team data + choices into percentages.

Every function here is PURE: same inputs -> same output, no randomness.
That makes them easy to test. Randomness lives in simulation.py.

How a make chance is built (see shot_probability and user_shot_probability):

    team's real 2P% or 3P%
      x matchup multiplier      (how this play type fares vs this defense)
      + defense adjustment      (only when the CPU shoots: zone / press / prevent)
      + home court bonus
      + user boosts             (only when the USER shoots: weakness, good look, clutch 3)
      -> clamped between 5% and 95% (55% for a boosted user three)

All the tuning knobs are the CAPITALIZED constants at the top of each section.
"""

from enum import Enum

from engine.models import DefenseType, MatchupTag, PlayType, ShotType, Team
from engine.teams import LEAGUE_AVG_PPP, LEAGUE_AVG_SHOOTING

HOME_COURT_BONUS = 0.01   # +1% on shots for the home team (tune later)

# Matchup multiplier cutoffs for the tag shown on each play button (tune later).
WEAKNESS_THRESHOLD = 1.04   # at or above: "🔥 Their weakness"
STRENGTH_THRESHOLD = 0.96   # at or below: "🧱 They defend this well"

# How each defense changes the make chance, in percentage points (tune later).
DEFENSE_ADJUSTMENTS = {
    DefenseType.ZONE:           {ShotType.TWO: -0.07, ShotType.THREE: +0.04},  # packs the paint
    DefenseType.PREVENT_THREES: {ShotType.TWO: +0.04, ShotType.THREE: -0.07},
    DefenseType.MAN_PRESSURE:   {ShotType.TWO: +0.03, ShotType.THREE: +0.03},  # pays off in turnovers
}

MIN_SHOT_PCT = 0.05
MAX_SHOT_PCT = 0.95

# Chance a possession ends in a turnover before a shot (tune later).
BASE_TURNOVER_RATE = {
    PlayType.ISOLATION: 0.12,      # riskiest: one player, the defense can load up
    PlayType.PICK_AND_ROLL: 0.09,
    PlayType.RUN_A_SET: 0.06,      # safest: the ball moves, but it eats clock
}
PRESSURE_TURNOVER_MULTIPLIER = 1.5
CATCH_AND_SHOOT_TURNOVER_RATE = 0.05   # a stolen inbounds pass
CATCH_AND_SHOOT_BONUS = 0.05           # a drawn-up look off a timeout is wide open

# Going for the steal: you guess which of the four players on the arc has the
# ball, so it works 1 time in 4. Guess wrong and they score.
STEAL_SUCCESS_RATE = 0.25


def matchup_multiplier(offense: Team, defense: Team, play: PlayType) -> float:
    """
    How much better or worse this play type is than normal for this matchup.

    Returns a number around 1.0:
      > 1.0 means the offense has the edge on this play
      < 1.0 means the defense has the edge

    It compares the offense's points per possession on this play, and the
    defense's PPP allowed on it, each to the league average, and multiplies
    the two edges. Example: an offense 5% above average against a defense
    that allows 3% more than average gives 1.05 * 1.03 = about 1.08.
    """
    league_avg = LEAGUE_AVG_PPP[play]
    offense_edge = offense.offense_ppp[play] / league_avg          # >1 = good offense on this play
    defense_edge = defense.defense_ppp_allowed[play] / league_avg  # >1 = leaky defense on this play
    return offense_edge * defense_edge


def matchup_tag(offense: Team, defense: Team, play: PlayType) -> MatchupTag:
    """
    Turn the multiplier into the simple tag the player sees after picking a play.
    Cutoffs are WEAKNESS_THRESHOLD and STRENGTH_THRESHOLD above.
    """
    multiplier = matchup_multiplier(offense, defense, play)
    if multiplier >= WEAKNESS_THRESHOLD:
        return MatchupTag.WEAKNESS
    if multiplier <= STRENGTH_THRESHOLD:
        return MatchupTag.STRENGTH
    return MatchupTag.EVEN


def shot_probability(
    offense: Team,
    defense: Team,
    play: PlayType,
    shot: ShotType,
    defense_choice: DefenseType | None = None,
    offense_is_home: bool = False,
) -> float:
    """
    Chance a shot goes in, from 0.0 to 1.0, before any user boosts.

      1. Start from the team's base 2P% or 3P%.
      2. Multiply by matchup_multiplier().
      3. If a defense_choice is given (only when the CPU shoots against the
         user's defense), add DEFENSE_ADJUSTMENTS: zone lowers 2s and raises 3s,
         prevent does the opposite, press raises both a little but forces
         more turnovers (see turnover_probability).
      4. Add HOME_COURT_BONUS if the shooting team is at home.
      5. Clamp between MIN_SHOT_PCT and MAX_SHOT_PCT.
    """
    base = offense.two_pt_pct if shot == ShotType.TWO else offense.three_pt_pct
    p = base * matchup_multiplier(offense, defense, play)
    if defense_choice is not None:
        p += DEFENSE_ADJUSTMENTS[defense_choice][shot]
    if offense_is_home:
        p += HOME_COURT_BONUS
    return max(MIN_SHOT_PCT, min(MAX_SHOT_PCT, p))


def catch_and_shoot_probability(shooter: Team, shot: ShotType, shooter_is_home: bool = False) -> float:
    """
    Chance a catch-and-shoot off an inbounds play goes in.
    It's too quick for any matchup to matter, so it's the team's base percentage
    plus a bonus for the open look the timeout drew up.
    """
    p = shooter.two_pt_pct if shot == ShotType.TWO else shooter.three_pt_pct
    p += CATCH_AND_SHOOT_BONUS
    if shooter_is_home:
        p += HOME_COURT_BONUS
    return max(MIN_SHOT_PCT, min(MAX_SHOT_PCT, p))


def turnover_probability(play: PlayType, defense_choice: DefenseType | None = None) -> float:
    """
    Chance the possession ends in a turnover before a shot.
    Each play has a base rate (iso riskiest, set play safest), and the
    press multiplies it by PRESSURE_TURNOVER_MULTIPLIER.
    """
    p = BASE_TURNOVER_RATE[play]
    if defense_choice == DefenseType.MAN_PRESSURE:
        p *= PRESSURE_TURNOVER_MULTIPLIER
    return p


# ---------------------------------------------------------------------------
# Player boosts: rewards for good decisions. They apply to the user's shots
# only, never the opponent's, and the UI shows each one on the shot buttons.
# ---------------------------------------------------------------------------

class Boost(Enum):
    WEAKNESS = "weakness"           # attacking a play the opponent defends badly
    GOOD_LOOK = "good_look"         # a shot that's above league average before boosts
    CLUTCH_THREE = "clutch_three"   # a 3 when you need one late


BOOST_AMOUNTS = {
    Boost.WEAKNESS: 0.08,
    Boost.GOOD_LOOK: 0.04,
    Boost.CLUTCH_THREE: 0.10,
}
CLUTCH_SECONDS = 40        # clutch threes apply inside this...
CLUTCH_MAX_DEFICIT = 6     # ...when trailing by 1 to this many (a one- or two-three game)
MAX_USER_THREE_PCT = 0.55  # even fully boosted, a 3 shouldn't feel automatic


def user_shot_boosts(
    user_team: Team,
    opponent: Team,
    play: PlayType | None,
    shot: ShotType,
    user_is_home: bool,
    score_diff: int,
    seconds_left: int,
) -> list[Boost]:
    """
    Which boosts the user earns on this shot. play=None means the
    catch-and-shoot off an inbounds play (no matchup, so no weakness boost).
    """
    boosts = []
    if play is None:
        before = catch_and_shoot_probability(user_team, shot, user_is_home)
    else:
        before = shot_probability(user_team, opponent, play, shot, None, user_is_home)
        if matchup_tag(user_team, opponent, play) == MatchupTag.WEAKNESS:
            boosts.append(Boost.WEAKNESS)
    if before > LEAGUE_AVG_SHOOTING[shot]:
        boosts.append(Boost.GOOD_LOOK)
    trailing_by = -score_diff
    if (shot == ShotType.THREE and 1 <= trailing_by <= CLUTCH_MAX_DEFICIT
            and seconds_left <= CLUTCH_SECONDS):
        boosts.append(Boost.CLUTCH_THREE)
    return boosts


def boost_total(boosts: list[Boost]) -> float:
    """Add up the percentage points a list of boosts is worth."""
    return sum(BOOST_AMOUNTS[b] for b in boosts)


def user_shot_probability(
    user_team: Team,
    opponent: Team,
    play: PlayType | None,
    shot: ShotType,
    user_is_home: bool = False,
    score_diff: int = 0,
    seconds_left: int = 999,
) -> float:
    """The user's make chance with boosts. play=None means catch-and-shoot."""
    if play is None:
        before = catch_and_shoot_probability(user_team, shot, user_is_home)
    else:
        before = shot_probability(user_team, opponent, play, shot, None, user_is_home)
    boosts = user_shot_boosts(user_team, opponent, play, shot, user_is_home, score_diff, seconds_left)
    return clamp(before + boost_total(boosts), shot)


def clamp(p: float, shot: ShotType | None = None) -> float:
    """Keep a make chance sensible. Boosted user 3s get a lower ceiling."""
    ceiling = MAX_USER_THREE_PCT if shot == ShotType.THREE else MAX_SHOT_PCT
    return max(MIN_SHOT_PCT, min(ceiling, p))
