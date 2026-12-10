# Clutch Time: Simulation Engine

The core of Clutch Time: a daily end-of-game basketball decision game.
This engine is plain Python with no web or database code yet. The FastAPI backend wraps it later.

## Setup

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
pytest                          # tests fail until you write the code. That's the point.
```

## How it's organized

```
engine/
  models.py       Data containers (Team, Scenario, GameState...). DONE.
  teams.py        Loads all 30 real NBA teams from engine/data/teams_<season>.json.
  scenarios.py    Random scenarios, plus a daily one seeded by date.
  data/           Team data saved by scripts/fetch_teams.py. Committed, so the game runs offline.
  probability.py  Math: team data + choices -> percentages. No randomness. BUILD FIRST.
  simulation.py   Dice rolls: resolves one possession at a time.      BUILD SECOND.
  game.py         Runs a full game: clock, score, possession, end.    BUILD THIRD.
cli.py            Play it in the terminal.                            BUILD FOURTH.
web/
  app.py          FastAPI server: turns HTTP requests into Game calls.
  static/         The page: scoreboard, buttons, play-by-play. Plain HTML/CSS/JS, no build step.
scripts/
  fetch_teams.py  Pulls real team stats from stats.nba.com (needs requirements-data.txt).
tests/            How the engine should behave. fixtures.py has made-up test teams.
```

## Playing

In the browser:

```bash
uvicorn web.app:app --reload
# then open http://127.0.0.1:8000
```

In the terminal:

```bash
python cli.py             # a random scenario
python cli.py --daily     # today's scenario, the same for everyone
python cli.py --seed 7    # replay a specific scenario
```

## Updating team data

```bash
pip install -r requirements-data.txt
python scripts/fetch_teams.py --season 2025-26
```

Base shot percentages are each team's real season 2P% / 3P% / FT%. Matchups come from
real points per possession by play type (offense and defense), grouped as
isolation = Isolation, pick-and-roll = ball handler + roll man, set play = off-screen + handoff + cut.

**Rule of thumb:** `probability` is pure math, `simulation` rolls dice, `game` keeps score,
and `cli` talks to the player. Keep them separate, because that separation is what lets the
same engine power a website later.

## Build order

1. `probability.py`: make `tests/test_probability.py` pass.
2. `simulation.py`: write `tests/test_simulation.py` yourself. Use `random.Random(42)`
   so results repeat.
3. `game.py`: get a full game running from start to buzzer.
4. `cli.py`: play it. Then play it 20 more times.
5. **Sanity check:** write a script that simulates 10,000 games with each strategy
   (always iso + 3, always set + 2, etc.). If one strategy always wins, rebalance.
   This is your blackjack simulator idea, applied to this game.

## Done when

You can run `python cli.py`, play a full game, and the results feel like real basketball:
close games, no strategy that always wins, and the clock running down properly.
