"""
Pull real NBA team data from stats.nba.com and save it for the engine.

Run once per season (the game itself never touches the network):
    pip install -r requirements-data.txt
    python scripts/fetch_teams.py --season 2025-26

Writes engine/data/teams_<season>.json with, for every team:
  - shooting: 2P%, 3P%, FT%                     -> the base shot percentages
  - offense_ppp / defense_ppp_allowed by play  -> the matchup multipliers
plus possession-weighted league averages for each play.

The game has three play types; the NBA's play-type data has more,
so they're grouped (possession-weighted):
  isolation      <- Isolation
  pick_and_roll  <- PRBallHandler + PRRollman
  run_a_set      <- OffScreen + Handoff + Cut
"""

import argparse
import json
import time
from datetime import date
from pathlib import Path

from nba_api.stats.endpoints import leaguedashteamstats, synergyplaytypes
from nba_api.stats.static import teams as static_teams

from cities import CITIES   # teams appear by home city only

PLAY_GROUPS = {
    "isolation": ["Isolation"],
    "pick_and_roll": ["PRBallHandler", "PRRollman"],
    "run_a_set": ["OffScreen", "Handoff", "Cut"],
}
SIDES = {"offense": "offensive", "defense": "defensive"}

OUT_DIR = Path(__file__).resolve().parent.parent / "engine" / "data"
PAUSE_SECONDS = 1.0     # be polite to stats.nba.com between calls
TIMEOUT_SECONDS = 30


def fetch_shooting(season: str) -> dict[int, dict]:
    """Team 2P%, 3P%, FT% for the regular season, keyed by team id."""
    df = leaguedashteamstats.LeagueDashTeamStats(
        season=season, per_mode_detailed="Totals", timeout=TIMEOUT_SECONDS
    ).get_data_frames()[0]
    shooting = {}
    for row in df.itertuples():
        two_made = row.FGM - row.FG3M
        two_att = row.FGA - row.FG3A
        shooting[row.TEAM_ID] = {
            "two_pt_pct": round(two_made / two_att, 4),
            "three_pt_pct": round(row.FG3M / row.FG3A, 4),
            "ft_pct": round(row.FTM / row.FTA, 4),
        }
    return shooting


def fetch_play_type(season: str, play_type: str, side: str) -> dict[int, tuple[float, float]]:
    """(points, possessions) per team for one play type on one side of the ball."""
    df = synergyplaytypes.SynergyPlayTypes(
        season=season,
        play_type_nullable=play_type,
        type_grouping_nullable=SIDES[side],
        player_or_team_abbreviation="T",
        per_mode_simple="Totals",
        timeout=TIMEOUT_SECONDS,
    ).get_data_frames()[0]
    return {row.TEAM_ID: (float(row.PTS), float(row.POSS)) for row in df.itertuples()}


def fetch_ppp(season: str) -> tuple[dict, dict]:
    """
    Per-team PPP for each game play type and side, plus league averages.
    Returns (team_ppp[team_id][side][play], league_avg[play]).
    """
    team_totals: dict[int, dict[str, dict[str, list[float]]]] = {}
    league_totals = {play: [0.0, 0.0] for play in PLAY_GROUPS}

    for play, synergy_types in PLAY_GROUPS.items():
        for synergy_type in synergy_types:
            for side in SIDES:
                print(f"  {synergy_type:<14} {side}")
                rows = fetch_play_type(season, synergy_type, side)
                time.sleep(PAUSE_SECONDS)
                for team_id, (pts, poss) in rows.items():
                    totals = (team_totals.setdefault(team_id, {})
                              .setdefault(side, {})
                              .setdefault(play, [0.0, 0.0]))
                    totals[0] += pts
                    totals[1] += poss
                    if side == "offense":
                        league_totals[play][0] += pts
                        league_totals[play][1] += poss

    team_ppp = {
        team_id: {
            side: {play: round(pts / poss, 4) for play, (pts, poss) in plays.items()}
            for side, plays in sides.items()
        }
        for team_id, sides in team_totals.items()
    }
    league_avg = {play: round(pts / poss, 4) for play, (pts, poss) in league_totals.items()}
    return team_ppp, league_avg


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--season", default="2025-26", help="e.g. 2025-26")
    args = parser.parse_args()

    print(f"Fetching {args.season} team shooting...")
    shooting = fetch_shooting(args.season)
    time.sleep(PAUSE_SECONDS)
    print(f"Fetching {args.season} play-type data...")
    team_ppp, league_avg = fetch_ppp(args.season)

    info = {t["id"]: t for t in static_teams.get_teams()}
    teams = []
    for team_id, shots in sorted(shooting.items(), key=lambda kv: CITIES[info[kv[0]]["abbreviation"]][1]):
        ppp = team_ppp[team_id]
        city, code = CITIES[info[team_id]["abbreviation"]]
        teams.append({
            "name": city,
            "abbreviation": code,
            **shots,
            "offense_ppp": ppp["offense"],
            "defense_ppp_allowed": ppp["defense"],
        })

    out = {
        "season": args.season,
        "source": "stats.nba.com via nba_api (regular season)",
        "fetched": date.today().isoformat(),
        "play_groups": PLAY_GROUPS,
        "league_avg_ppp": league_avg,
        "teams": teams,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"teams_{args.season}.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    print(f"Wrote {len(teams)} teams to {path}")


if __name__ == "__main__":
    main()
