"""
Two made-up teams with known numbers, so tests don't break when real data changes.

Their PPP is written relative to the league average, so a matchup edge stays the
same size whatever season is loaded: e.g. LOS_ANGELES allow 5.4% more than average
on isolation, so HOUSTON isolations always look like a weakness.
"""

from engine.models import PlayType, Team
from engine.teams import LEAGUE_AVG_PPP


def _relative(ratios: dict[PlayType, float]) -> dict[PlayType, float]:
    return {play: LEAGUE_AVG_PPP[play] * ratio for play, ratio in ratios.items()}


HOUSTON = Team(
    name="Test Houston",
    abbreviation="HOU",
    two_pt_pct=0.53,
    three_pt_pct=0.35,
    ft_pct=0.76,
    offense_ppp=_relative({
        PlayType.ISOLATION: 1.033,
        PlayType.PICK_AND_ROLL: 1.011,
        PlayType.RUN_A_SET: 1.030,
    }),
    defense_ppp_allowed=_relative({
        PlayType.ISOLATION: 0.913,
        PlayType.PICK_AND_ROLL: 0.967,
        PlayType.RUN_A_SET: 0.980,
    }),
)

LOS_ANGELES = Team(
    name="Test Los Angeles",
    abbreviation="LA",
    two_pt_pct=0.55,
    three_pt_pct=0.36,
    ft_pct=0.79,
    offense_ppp=_relative({
        PlayType.ISOLATION: 1.087,
        PlayType.PICK_AND_ROLL: 1.033,
        PlayType.RUN_A_SET: 1.000,
    }),
    defense_ppp_allowed=_relative({
        PlayType.ISOLATION: 1.054,
        PlayType.PICK_AND_ROLL: 0.989,
        PlayType.RUN_A_SET: 1.020,
    }),
)
