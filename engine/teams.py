"""
Real NBA teams, loaded from engine/data/teams_<season>.json.

That file is made by scripts/fetch_teams.py from stats.nba.com, so the game
itself never needs the network. Phase 2 replaces this with Postgres.

Each team's real 2P% / 3P% / FT% are its base shot percentages, and its real
points per possession by play type (offense and defense) drive the matchups.
"""

import json
from pathlib import Path

from engine.models import PlayType, ShotType, Team

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_SEASON = "2025-26"


def _ppp_by_play(raw: dict[str, float]) -> dict[PlayType, float]:
    return {PlayType(key): value for key, value in raw.items()}


def load_league(season: str = DEFAULT_SEASON) -> tuple[list[Team], dict[PlayType, float]]:
    """All teams for a season, plus the league-average PPP for each play."""
    data = json.loads((DATA_DIR / f"teams_{season}.json").read_text())
    teams = [
        Team(
            name=t["name"],
            abbreviation=t["abbreviation"],
            two_pt_pct=t["two_pt_pct"],
            three_pt_pct=t["three_pt_pct"],
            ft_pct=t["ft_pct"],
            offense_ppp=_ppp_by_play(t["offense_ppp"]),
            defense_ppp_allowed=_ppp_by_play(t["defense_ppp_allowed"]),
        )
        for t in data["teams"]
    ]
    return teams, _ppp_by_play(data["league_avg_ppp"])


ALL_TEAMS, LEAGUE_AVG_PPP = load_league()
TEAMS_BY_ABBREVIATION = {team.abbreviation: team for team in ALL_TEAMS}

# League-average make rate for each shot (a simple mean across teams).
LEAGUE_AVG_SHOOTING = {
    ShotType.TWO: sum(t.two_pt_pct for t in ALL_TEAMS) / len(ALL_TEAMS),
    ShotType.THREE: sum(t.three_pt_pct for t in ALL_TEAMS) / len(ALL_TEAMS),
}
