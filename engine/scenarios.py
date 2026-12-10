"""
Scenario generation: who's playing, the score, the clock.

random_scenario(rng)  -> a fresh setup from any rng
daily_scenario(day)   -> the same setup for everyone on a given date

Seeding by date means the daily game needs no database: every player (and
later, the FastAPI backend) computes the identical scenario on its own.
"""

import random
from datetime import date

from engine.models import Scenario, Team
from engine.teams import ALL_TEAMS

# Tune these to change how hard / varied scenarios are.
SECONDS_RANGE = (90, 180)       # 1:30 to 3:00 left
SCORE_DIFF_RANGE = (-6, 3)      # from the user's side; usually trailing, sometimes protecting a lead
TIMEOUTS_RANGE = (0, 3)


def random_scenario(rng: random.Random, teams: list[Team] = ALL_TEAMS) -> Scenario:
    user_team, opponent = rng.sample(teams, 2)
    return Scenario(
        user_team=user_team,
        opponent=opponent,
        user_is_home=rng.random() < 0.5,
        score_diff=rng.randint(*SCORE_DIFF_RANGE),
        seconds_left=rng.randint(*SECONDS_RANGE),
        user_timeouts=rng.randint(*TIMEOUTS_RANGE),
        user_has_ball=rng.random() < 0.5,
    )


def daily_scenario(day: date | None = None, teams: list[Team] = ALL_TEAMS) -> Scenario:
    """Everyone who plays on the same date gets the same scenario."""
    day = day or date.today()
    return random_scenario(random.Random(f"clutch-time-{day.isoformat()}"), teams)
