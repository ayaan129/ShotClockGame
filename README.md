# Shot Clock

An end-of-game basketball decision game. You get the last 1:30 to 3:00 of a
close game between two real NBA teams (by city), and you call every possession:
the play and the shot on offense, the defense (or a steal or a foul) on defense.

It runs in the browser (FastAPI + a plain HTML/CSS/JS page) and in the terminal.

## Setup

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
pytest                          # all tests should pass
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

## How the code fits together

```
                 ┌──────────────── the browser ────────────────┐
                 │ index.html  page skeleton                   │
                 │ app.js      buttons, scoreboard, shot clock │
                 │ arena.js    background art (crowd, court)   │
                 │ steal.js    steal minigame court            │
                 │ style.css   every look                      │
                 └──────────────────┬──────────────────────────┘
                                    │ JSON over HTTP
               web/app.py  (FastAPI: turns requests into Game calls)
                                    │                 cli.py (terminal) calls
                                    ▼                 the same Game directly
   engine/game.py        Game: score, clock, possession, overtime, end
        │  asks
   engine/simulation.py  rolls the dice for one possession
        │  asks
   engine/probability.py the odds: shooting %, matchups, boosts (no randomness)
        │  reads
   engine/teams.py       real team stats from engine/data/teams_<season>.json
```

**Rule of thumb:** `probability` is pure math, `simulation` rolls dice, `game`
keeps score, and the front ends (`web/`, `cli.py`) only talk to the player.
Game rules never live in the front ends: if a rule changes, change the engine.

### Every file

```
engine/
  models.py        Data containers: Team, Scenario, GameState, PossessionResult, StealOutcome.
  teams.py         Loads all 30 teams and league averages from engine/data/.
  scenarios.py     Random scenarios, plus a daily one seeded by date.
  probability.py   The odds. Every tuning knob is a CAPITALIZED constant at the top.
  simulation.py    Dice rolls for each kind of possession, and the CPU's play calling.
  game.py          The Game class. Its docstring lists every action and how a turn flows.
  data/            Team data saved by scripts/fetch_teams.py (committed, so no network needed).
web/
  app.py           The API (its docstring lists the endpoints) and in-memory game sessions.
  team_colors.py   Each team's two colors, for the crowd, court and scoreboard.
  static/          The page. No build step; edit and refresh.
                   Bump the ?v= numbers in index.html after changes so browsers reload them.
cli.py             Terminal version. The only file that uses print() and input().
scripts/
  balance.py       Plays thousands of games with fixed strategies to check balance.
  fetch_teams.py   Pulls real team stats from stats.nba.com (needs requirements-data.txt).
  cities.py        Maps NBA abbreviations to city names and short codes.
tests/             pytest tests for each engine layer and the API. fixtures.py has made-up teams.
render.yaml        Hosting on Render's free plan (auto-deploys on push).
```

### Where to look when you want to change...

| Change | File |
| --- | --- |
| Shot percentages, boosts, turnover rates, steal odds | `engine/probability.py` (constants at the top) |
| How long plays take, how the CPU picks plays | `engine/simulation.py` |
| When buttons appear (timeout, foul, hold...), overtime, CPU fouls | `engine/game.py` |
| Starting score / clock / timeout ranges | `engine/scenarios.py` |
| Button text, the jumbotron's big calls, the 24-second clock | `web/static/app.js` |
| The crowd, stands and floor art | `web/static/arena.js` |
| The steal court and its players | `web/static/steal.js` |
| Colors, sizes, phone layout | `web/static/style.css` |

## Updating team data

```bash
pip install -r requirements-data.txt
python scripts/fetch_teams.py --season 2025-26
```

Base shot percentages are each team's real season 2P% / 3P% / FT%. Matchups come from
real points per possession by play type (offense and defense), grouped as
isolation = Isolation, pick-and-roll = ball handler + roll man, set play = off-screen + handoff + cut.

## Checking balance

```bash
python scripts/balance.py -n 2000
```

Good balance: smart play wins clearly more than random play, no single dumb
strategy wins everything, and big deficits are hard but not hopeless.
