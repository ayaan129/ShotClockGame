"""
Data models for the Shot Clock engine.

These are just containers for data. No game logic lives here.
Everything else in the engine passes these objects around.
"""

from dataclasses import dataclass, field
from enum import Enum


# ---------------------------------------------------------------------------
# Choices the player can make
# ---------------------------------------------------------------------------

class PlayType(Enum):
    ISOLATION = "isolation"
    PICK_AND_ROLL = "pick_and_roll"
    RUN_A_SET = "run_a_set"


class ShotType(Enum):
    TWO = 2
    THREE = 3


class DefenseType(Enum):
    MAN_PRESSURE = "man_pressure"
    ZONE = "zone"
    PREVENT_THREES = "prevent_threes"


class SituationalAction(Enum):
    TIMEOUT = "timeout"
    FOUL = "foul"
    HOLD_FOR_LAST_SHOT = "hold_for_last_shot"
    CATCH_AND_SHOOT = "catch_and_shoot"   # only right after a timeout
    GO_FOR_STEAL = "go_for_steal"         # on defense: guess who has the ball, or give up a score
    RUN_OUT_CLOCK = "run_out_clock"       # ahead, inside the shot clock: dribble it out


class MatchupTag(Enum):
    """How a play matches up. Revealed to the player after they pick it."""
    WEAKNESS = "🔥 Their weakness"
    EVEN = "➖ Even matchup"
    STRENGTH = "🧱 They defend this well"


# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------

@dataclass
class Team:
    name: str                # city name only, e.g. "Boston" (no team nicknames)
    abbreviation: str        # e.g. "BOS"; used in play-by-play lines
    two_pt_pct: float        # e.g. 0.54
    three_pt_pct: float      # e.g. 0.36
    ft_pct: float            # e.g. 0.78
    # Real points per possession by play type, from engine/data/teams_<season>.json.
    # Compared to the league average to find each matchup's strengths and weaknesses.
    offense_ppp: dict[PlayType, float] = field(default_factory=dict)
    defense_ppp_allowed: dict[PlayType, float] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Scenario + live game state
# ---------------------------------------------------------------------------

@dataclass
class Scenario:
    """The starting setup for one game: teams, score, clock and timeouts.
    Made by scenarios.py (random, or the same for everyone on a given day)."""
    user_team: Team
    opponent: Team
    user_is_home: bool
    score_diff: int          # from the user's side: -4 means down 4
    seconds_left: int        # between 90 and 180
    user_timeouts: int
    user_has_ball: bool


@dataclass
class GameState:
    """Everything that changes while a game is played."""
    user_score: int
    opp_score: int
    seconds_left: int
    user_timeouts: int
    user_has_ball: bool
    play_log: list[str] = field(default_factory=list)   # play-by-play lines
    is_over: bool = False
    inbounds_play_pending: bool = False   # after a timeout: catch-and-shoot is on offer
    period: int = 4                       # 4 = 4th quarter, 5 = 1st overtime, 6 = 2nd...

    @property
    def score_diff(self) -> int:
        return self.user_score - self.opp_score


@dataclass
class PossessionResult:
    """What happened on one possession. The UI turns this into play-by-play."""
    points: int
    seconds_used: int
    description: str
    turnover: bool = False


@dataclass
class StealOutcome:
    """What happened on a steal attempt, so a front end can replay it.

    Spots are numbered 0-3 left to right as seen from behind the basket
    (see simulation.STEAL_SPOTS). kind: "steal", "three" or "and_one"."""
    picked: int
    ball_handler: int
    kind: str
    free_throw_made: bool = False

    @property
    def success(self) -> bool:
        return self.kind == "steal"
