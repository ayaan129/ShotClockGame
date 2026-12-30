"""
Tests for the web API: it should drive a full game through HTTP alone.
"""

import random

from fastapi.testclient import TestClient

from web.app import app

client = TestClient(app)


def new_game(**body) -> dict:
    res = client.post("/api/games", json=body)
    assert res.status_code == 200
    return res.json()


def test_index_page_loads():
    res = client.get("/")
    assert res.status_code == 200
    assert "SHOT" in res.text


def test_same_seed_same_scenario():
    a, b = new_game(seed=7), new_game(seed=7)
    assert a["id"] != b["id"]
    for key in ("user", "opponent", "user_score", "opp_score", "seconds_left", "user_timeouts"):
        assert a[key] == b[key]


def test_daily_game():
    g = new_game(mode="daily")
    assert g["mode"] == "daily"
    assert g["seed"] is None


def test_shot_options_reveal_the_matchup():
    g = new_game(seed=7)
    res = client.get(f"/api/games/{g['id']}/shots", params={"play": "isolation"})
    body = res.json()
    assert body["matchup"] in ("weakness", "even", "strength")
    assert [s["value"] for s in body["shots"]] == [2, 3]
    assert all(0.05 <= s["pct"] <= 0.95 for s in body["shots"])


def test_catch_and_shoot_options_have_no_matchup():
    g = new_game(seed=7)
    body = client.get(f"/api/games/{g['id']}/shots", params={"play": "catch_and_shoot"}).json()
    assert body["matchup"] is None


def test_unknown_play_and_game():
    g = new_game(seed=7)
    assert client.get(f"/api/games/{g['id']}/shots", params={"play": "dunk"}).status_code == 422
    assert client.get("/api/games/nope").status_code == 404


def test_wrong_side_is_a_400():
    g = new_game(seed=7)
    wrong = {"type": "defense", "defense": "zone"} if g["user_has_ball"] else \
            {"type": "offense", "play": "isolation", "shot": 2}
    res = client.post(f"/api/games/{g['id']}/actions", json=wrong)
    assert res.status_code == 400


def test_missing_shot_is_a_400():
    for seed in range(50):
        g = new_game(seed=seed)
        if g["user_has_ball"]:
            res = client.post(f"/api/games/{g['id']}/actions", json={"type": "offense", "play": "isolation"})
            assert res.status_code == 400
            return


def test_full_game_over_http():
    rng = random.Random(42)
    for seed in range(20):
        g = new_game(seed=seed)
        while not g["is_over"]:
            if g["user_has_ball"]:
                action = {"type": "offense", "play": rng.choice(["isolation", "pick_and_roll", "run_a_set"]),
                          "shot": rng.choice([2, 3])}
            else:
                action = {"type": "defense", "defense": rng.choice(["man_pressure", "zone", "prevent_threes"])}
            res = client.post(f"/api/games/{g['id']}/actions", json=action)
            assert res.status_code == 200
            g = res.json()
        assert g["seconds_left"] == 0
        assert g["result"] in ("WIN", "LOSS", "PUSH")
        assert g["actions"] == []


def test_shot_options_include_boosts():
    g = new_game(seed=7)
    body = client.get(f"/api/games/{g['id']}/shots", params={"play": "isolation"}).json()
    for s in body["shots"]:
        assert s["pct"] >= s["base_pct"]
        assert all(b["id"] in ("weakness", "good_look", "clutch_three") for b in s["boosts"])
        if body["matchup"] == "weakness":
            assert any(b["id"] == "weakness" for b in s["boosts"])


def test_every_team_has_colors():
    from engine.teams import ALL_TEAMS
    from web.team_colors import TEAM_COLORS
    assert {t.abbreviation for t in ALL_TEAMS} <= set(TEAM_COLORS)
    g = new_game(seed=7)
    assert g["user"]["colors"]["primary"].startswith("#")


def test_game_view_has_the_period():
    g = new_game(seed=7)
    assert g["period"] == 4
    assert g["period_name"] == "4th quarter"


def test_run_out_the_clock_over_http(monkeypatch):
    from engine import game as game_module
    from web.app import sessions
    monkeypatch.setattr(game_module, "CPU_FOUL_RATE", 0)
    g = new_game(seed=7)
    s = sessions[g["id"]].game.state
    s.user_has_ball, s.seconds_left, s.user_score, s.opp_score = True, 15, 103, 100
    view = client.get(f"/api/games/{g['id']}").json()
    assert "run_out_clock" in view["actions"]
    assert view["cpu_may_foul"]
    res = client.post(f"/api/games/{g['id']}/actions", json={"type": "run_out"})
    assert res.status_code == 200
    assert res.json()["is_over"] and res.json()["result"] == "WIN"


def test_old_games_are_dropped(monkeypatch):
    from web import app as web_app
    g = new_game(seed=7)
    s = web_app.sessions[g["id"]]
    s.last_used -= web_app.SESSION_TTL_SECONDS + 1     # pretend it sat idle too long
    new_game(seed=8)                                   # a new game tidies up
    res = client.get(f"/api/games/{g['id']}")
    assert res.status_code == 404
    assert "expired" in res.json()["detail"]


def test_session_count_is_capped(monkeypatch):
    from web import app as web_app
    monkeypatch.setattr(web_app, "MAX_SESSIONS", 3)
    ids = [new_game(seed=i)["id"] for i in range(6)]
    assert len(web_app.sessions) <= 4                  # pruned before each new game is added
    assert ids[-1] in web_app.sessions


def test_violation_over_http():
    g = new_game(seed=7)
    if not g["user_has_ball"]:
        g = client.post(f"/api/games/{g['id']}/actions", json={"type": "defense", "defense": "zone"}).json()
    if g["is_over"] or not g["user_has_ball"]:
        return
    res = client.post(f"/api/games/{g['id']}/actions", json={"type": "violation"})
    assert res.status_code == 200
    assert "shot clock violation" in res.json()["log"][-1]


def test_page_files_are_never_stale():
    for path in ("/", "/static/style.css", "/static/app.js"):
        assert client.get(path).headers["cache-control"] == "no-cache"


def test_offense_seconds_used_over_http(monkeypatch):
    from engine import game as game_module
    from web.app import sessions
    monkeypatch.setattr(game_module, "CPU_FOUL_RATE", 0)
    g = new_game(seed=7)
    s = sessions[g["id"]].game.state
    s.user_has_ball, s.seconds_left = True, 100
    res = client.post(f"/api/games/{g['id']}/actions",
                      json={"type": "offense", "play": "isolation", "shot": 2, "seconds_used": 9})
    assert res.status_code == 200 and res.json()["seconds_left"] == 91
    bad = client.post(f"/api/games/{g['id']}/actions",
                      json={"type": "offense", "play": "isolation", "shot": 2, "seconds_used": 30})
    assert bad.status_code == 422


def test_steal_over_http_reports_what_happened():
    from web.app import sessions
    g = new_game(seed=7)
    s = sessions[g["id"]].game.state
    s.user_has_ball, s.seconds_left = False, 100
    missing = client.post(f"/api/games/{g['id']}/actions", json={"type": "steal"})
    assert missing.status_code == 400
    res = client.post(f"/api/games/{g['id']}/actions", json={"type": "steal", "target": 2}).json()
    st = res["last_steal"]
    assert st["picked"] == 2 and st["kind"] in ("steal", "three", "and_one")
    assert res["tuning"]["steal_spots"] == ["left wing", "left slot", "right slot", "right wing"]
