"""
The web version: a small FastAPI app around the engine.

    uvicorn web.app:app --reload
    then open http://127.0.0.1:8000

All game logic stays in engine/. This file only turns HTTP requests into
Game method calls and Game state into JSON. The page in web/static/ draws it.

The API the page (web/static/app.js) uses:

    GET  /                               the page itself (index.html)
    POST /api/games                      start a game -> full game JSON
    GET  /api/games/{id}                 current game JSON
    GET  /api/games/{id}/shots?play=...  make chances + boosts for a picked play
    POST /api/games/{id}/actions         do something (offense, steal...) -> game JSON

Every response that returns a game uses game_view() below, so that function
is the complete list of what the browser knows about a game.
"""

import random
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from engine import probability, scenarios, simulation
from engine.game import Game, period_name
from engine.models import DefenseType, PlayType, ShotType, Team
from web.team_colors import colors_for

STATIC_DIR = Path(__file__).resolve().parent / "static"
CATCH_AND_SHOOT = "catch_and_shoot"

app = FastAPI(title="Shot Clock")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.middleware("http")
async def always_fresh_page(request, call_next):
    """Make browsers check for a newer page, script and stylesheet on every load
    (a quick "not modified" when nothing changed), so updates show up right away."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@dataclass
class Session:
    """One player's game, kept in memory under a random id."""
    game: Game
    mode: str
    seed: int | None
    last_used: float = field(default_factory=time.monotonic)


# Games live in memory, so a restart ends them; the page starts a fresh game
# when that happens. Old games are dropped so memory stays bounded when the
# game is public: anything idle for SESSION_TTL_SECONDS, and the oldest past
# MAX_SESSIONS.
SESSION_TTL_SECONDS = 2 * 60 * 60
MAX_SESSIONS = 5_000
sessions: dict[str, Session] = {}


def prune_sessions(now: float | None = None) -> None:
    """Drop idle games, then the oldest ones if there are still too many."""
    now = time.monotonic() if now is None else now
    for game_id in [g for g, s in sessions.items() if now - s.last_used > SESSION_TTL_SECONDS]:
        del sessions[game_id]
    if len(sessions) > MAX_SESSIONS:
        oldest = sorted(sessions, key=lambda g: sessions[g].last_used)
        for game_id in oldest[: len(sessions) - MAX_SESSIONS]:
            del sessions[game_id]


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------

# Pydantic checks each request body against these, so a bad request gets a
# 422 error before it ever reaches the engine.

class NewGameRequest(BaseModel):
    mode: Literal["random", "daily"] = "random"
    seed: int | None = None


class ActionRequest(BaseModel):
    """One player decision. `type` picks the Game method (see take_action);
    the other fields are only needed by some types."""
    type: Literal["offense", "defense", "timeout", "catch_and_shoot", "hold", "foul", "steal", "run_out", "violation"]
    play: PlayType | None = None
    shot: ShotType | None = None
    defense: DefenseType | None = None
    target: int | None = Field(None, ge=0, le=3)   # steal: which player on the arc, 0-3
    # Offense: how long the player took on the 24-second shot clock. The game
    # clock runs off exactly that. Without it, the play's simulated length is used.
    seconds_used: int | None = Field(None, ge=1, le=24)


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------

def team_view(team: Team) -> dict:
    """A team as JSON, with its colors for the crowd, court and scoreboard."""
    return {
        "name": team.name,
        "abbreviation": team.abbreviation,
        "two_pt_pct": team.two_pt_pct,
        "three_pt_pct": team.three_pt_pct,
        "ft_pct": team.ft_pct,
        "colors": colors_for(team.abbreviation),
    }


# Fixed info the page shows on the play buttons (clock use, turnover risk).
PLAYS = [
    {
        "id": play.value,
        "name": simulation.PLAY_NAMES[play],
        "seconds": list(simulation.CLOCK_USAGE[play]),
        "turnover_risk": probability.turnover_probability(play),
    }
    for play in PlayType
]

# Other engine constants the page needs for its button labels and the steal scene.
TUNING = {
    "catch_and_shoot_seconds": list(simulation.CATCH_AND_SHOOT_SECONDS),
    "catch_and_shoot_turnover_risk": probability.CATCH_AND_SHOOT_TURNOVER_RATE,
    "steal_success_rate": probability.STEAL_SUCCESS_RATE,
    "steal_spots": list(simulation.STEAL_SPOTS),
}


def game_view(game_id: str, session: Session) -> dict:
    """Everything the page needs to draw the game: score, clock, which buttons
    to show ("actions"), the play-by-play log, and the result once it's over."""
    game, s, sc = session.game, session.game.state, session.game.scenario
    return {
        "id": game_id,
        "mode": session.mode,
        "seed": session.seed,
        "user": team_view(sc.user_team),
        "opponent": team_view(sc.opponent),
        "user_is_home": sc.user_is_home,
        "start_score_diff": sc.score_diff,
        "start_seconds": sc.seconds_left,
        "user_score": s.user_score,
        "opp_score": s.opp_score,
        "seconds_left": s.seconds_left,
        "period": s.period,
        "period_name": period_name(s.period),
        "user_timeouts": s.user_timeouts,
        "user_has_ball": s.user_has_ball,
        "inbounds_play_pending": s.inbounds_play_pending,
        "actions": [a.value for a in game.available_situational_actions()],
        "cpu_may_foul": game.cpu_may_foul(),
        "last_steal": (
            {"picked": game.last_steal.picked, "ball_handler": game.last_steal.ball_handler,
             "kind": game.last_steal.kind, "free_throw_made": game.last_steal.free_throw_made}
            if game.last_steal else None
        ),
        "plays": PLAYS,
        "tuning": TUNING,
        "log": s.play_log,
        "is_over": s.is_over,
        "result": game.result() if s.is_over else None,
    }


def get_session(game_id: str) -> Session:
    """Look up a game (404 if it expired or the server restarted) and mark it used."""
    if game_id not in sessions:
        raise HTTPException(404, "That game has expired. Starting a new one.")
    session = sessions[game_id]
    session.last_used = time.monotonic()
    return session


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/games")
def new_game(req: NewGameRequest) -> dict:
    """Daily: today's shared scenario. Random: a seeded one, so it can be replayed."""
    if req.mode == "daily":
        seed = None
        scenario = scenarios.daily_scenario()
    else:
        seed = req.seed if req.seed is not None else random.randrange(10_000)
        scenario = scenarios.random_scenario(random.Random(seed))
    prune_sessions()
    game_id = uuid.uuid4().hex
    sessions[game_id] = Session(Game(scenario), req.mode, seed)
    return game_view(game_id, sessions[game_id])


@app.get("/api/games/{game_id}")
def get_game(game_id: str) -> dict:
    return game_view(game_id, get_session(game_id))


@app.get("/api/games/{game_id}/shots")
def shot_options(game_id: str, play: str) -> dict:
    """
    Make chances for a play the user has picked, plus the matchup reveal.
    play is a PlayType value, or "catch_and_shoot" for the inbounds play.
    """
    game = get_session(game_id).game
    sc = game.scenario
    if play == CATCH_AND_SHOOT:
        play_type, matchup = None, None
    else:
        try:
            play_type = PlayType(play)
        except ValueError:
            raise HTTPException(422, f"Unknown play: {play}")
        matchup = probability.matchup_tag(sc.user_team, sc.opponent, play_type).name.lower()

    def before_boosts(shot: ShotType) -> float:
        if play_type is None:
            return probability.catch_and_shoot_probability(sc.user_team, shot, sc.user_is_home)
        return probability.shot_probability(sc.user_team, sc.opponent, play_type, shot, None, sc.user_is_home)

    return {
        "play": play,
        "matchup": matchup,
        "shots": [
            {
                "value": shot.value,
                "name": simulation.SHOT_NAMES[shot],
                "base_pct": round(before_boosts(shot), 4),
                "boosts": [
                    {"id": b.value, "amount": probability.BOOST_AMOUNTS[b]}
                    for b in game.shot_boosts(play_type, shot)
                ],
                "pct": round(game.shot_chance(play_type, shot), 4),
            }
            for shot in ShotType
        ],
    }


def _needs(value, name: str):
    """Fail with a clear message when an action is missing a field it needs."""
    if value is None:
        raise ValueError(f"This action needs a {name}.")
    return value


@app.post("/api/games/{game_id}/actions")
def take_action(game_id: str, action: ActionRequest) -> dict:
    """Route one decision to the matching Game method, then return the new state.
    The engine raises ValueError for anything illegal; that becomes a 400."""
    session = get_session(game_id)
    game = session.game
    try:
        match action.type:
            case "offense":
                game.play_offense(_needs(action.play, "play"), _needs(action.shot, "shot"), action.seconds_used)
            case "defense":
                game.play_defense(_needs(action.defense, "defense"))
            case "timeout":
                game.use_timeout()
            case "catch_and_shoot":
                game.catch_and_shoot(_needs(action.shot, "shot"), action.seconds_used)
            case "hold":
                game.hold_for_last_shot(_needs(action.play, "play"), _needs(action.shot, "shot"))
            case "foul":
                game.foul()
            case "steal":
                game.go_for_steal(_needs(action.target, "player to steal from"))
            case "run_out":
                game.run_out_clock()
            case "violation":
                game.shot_clock_violation()
    except ValueError as e:
        raise HTTPException(400, str(e))
    return game_view(game_id, session)
