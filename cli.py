"""
Play Shot Clock in the terminal.

    python cli.py             a random scenario
    python cli.py --daily     today's scenario (the same for everyone)
    python cli.py --seed 7    a specific scenario, to replay it

This is the only file that uses print() and input().
The engine itself stays clean so the web version can reuse it.
"""

import argparse
import random

from engine import probability, scenarios, simulation
from engine.game import Game, period_name
from engine.models import (
    DefenseType,
    MatchupTag,
    PlayType,
    Scenario,
    ShotType,
    SituationalAction,
    Team,
)

DEFENSE_LABELS = {
    DefenseType.MAN_PRESSURE: "Press    forces turnovers, but gives up easier shots",
    DefenseType.ZONE: "Zone     takes away 2s, leaves 3s more open",
    DefenseType.PREVENT_THREES: "Prevent  takes away 3s, opens up the lane",
}

# Shown after the player picks a play: the matchup stays hidden until then.
MATCHUP_REVEALS = {
    MatchupTag.WEAKNESS: "🔥 You found their weakness!",
    MatchupTag.EVEN: "➖ Even matchup.",
    MatchupTag.STRENGTH: "🧱 They defend this well.",
}

ACTION_LABELS = {
    SituationalAction.TIMEOUT: "⏸  Call timeout    sets up an inbounds play with a catch-and-shoot option",
    SituationalAction.CATCH_AND_SHOOT: (
        f"🎯 Catch and shoot "
        f"{simulation.CATCH_AND_SHOOT_SECONDS[0]}-{simulation.CATCH_AND_SHOOT_SECONDS[1]}s  "
        f"{probability.CATCH_AND_SHOOT_TURNOVER_RATE:.0%} turnover risk   wide-open look, saves clock"
    ),
    SituationalAction.GO_FOR_STEAL: (
        f"🎲 Go for the steal  guess which of the 4 on the arc has the ball "
        f"({probability.STEAL_SUCCESS_RATE:.0%}); guess wrong and they score"
    ),
    SituationalAction.FOUL: "✋ Foul            they shoot 2 free throws, then you get the ball",
    SituationalAction.HOLD_FOR_LAST_SHOT: "⏳ Hold for the last shot   run the clock out, shoot at the buzzer",
    SituationalAction.RUN_OUT_CLOCK: "⌛ Run out the clock   dribble it out, no shot (they may foul you)",
}


def format_clock(seconds: int) -> str:
    """95 -> '1:35'."""
    mins, secs = divmod(seconds, 60)
    return f"{mins}:{secs:02d}"


def show_scoreboard(game: Game) -> None:
    """One line: score, period, clock and timeouts left."""
    s = game.state
    period = "4th" if s.period == 4 else period_name(s.period)
    print(f"\n{game.scenario.user_team.abbreviation} {s.user_score} - "
          f"{s.opp_score} {game.scenario.opponent.abbreviation}  |  "
          f"{period} {format_clock(s.seconds_left)}  |  Timeouts: {s.user_timeouts}")


def choose(prompt: str, options: list[tuple[str, object]], keys: list[str] | None = None) -> object:
    """
    Show (label, value) options, return the value the player picks.
    Options are numbered 1, 2, 3... unless custom keys are given.
    """
    keys = keys or [str(n) for n in range(1, len(options) + 1)]
    print(f"\n{prompt}")
    for key, (label, _) in zip(keys, options):
        print(f"  {key}. {label}")
    while True:
        raw = input("> ").strip()
        if raw in keys:
            return options[keys.index(raw)][1]
        print(f"  Pick one of: {', '.join(keys)}.")


# ---------------------------------------------------------------------------
# Menus
# ---------------------------------------------------------------------------

def play_options(game: Game) -> list[tuple[str, PlayType]]:
    """Each play with its clock cost and turnover risk. The matchup stays hidden."""
    options = []
    for play in PlayType:
        low, high = simulation.CLOCK_USAGE[play]
        risk = probability.turnover_probability(play)
        label = f"{simulation.PLAY_NAMES[play]:<14} {low:>2}-{high}s  {risk:>3.0%} turnover risk"
        options.append((label, play))
    return options


def reveal_matchup(game: Game, play: PlayType) -> None:
    """After the pick, tell the player how the play matches up."""
    tag = probability.matchup_tag(game.scenario.user_team, game.scenario.opponent, play)
    print(f"  {MATCHUP_REVEALS[tag]}")


BOOST_LABELS = {
    probability.Boost.WEAKNESS: "🔥 weakness",
    probability.Boost.GOOD_LOOK: "✅ good look",
    probability.Boost.CLUTCH_THREE: "🧊 clutch three",
}


def choose_shot(game: Game, play: PlayType | None) -> ShotType:
    """
    Each shot with its make chance and any boosts. play=None means the
    catch-and-shoot off an inbounds play.
    """
    options = []
    for shot in ShotType:
        pct = game.shot_chance(play, shot)
        boosts = game.shot_boosts(play, shot)
        extra = ""
        if boosts:
            extra = "   " + ", ".join(
                f"{BOOST_LABELS[b]} +{probability.BOOST_AMOUNTS[b]:.0%}" for b in boosts
            )
        options.append((f"{simulation.SHOT_NAMES[shot]:<10} {pct:.0%} chance to make{extra}", shot))
    # Key each shot by its point value, so typing 2 means a 2 and 3 means a 3.
    return choose("Which shot?", options, keys=[str(shot.value) for shot in ShotType])


def take_turn(game: Game) -> str:
    """One decision from the player. Returns the play-by-play line.

    Offense menu: the three plays, then any situational actions (timeout,
    catch-and-shoot, hold, run out). Defense menu: the three defenses, then
    steal / foul. Each choice maps to one Game method, just like web/app.py."""
    actions = game.available_situational_actions()
    action_options = [(ACTION_LABELS[a], a) for a in actions]

    if game.state.user_has_ball:
        prompt = "Inbounds play. Call a play:" if game.state.inbounds_play_pending else "Your ball. Call a play:"
        if game.cpu_may_foul():
            prompt = f"{game.scenario.opponent.abbreviation} is behind and may foul you. {prompt}"
        choice = choose(prompt, play_options(game) + action_options)
        if choice == SituationalAction.TIMEOUT:
            return game.use_timeout()
        if choice == SituationalAction.RUN_OUT_CLOCK:
            return game.run_out_clock()
        if choice == SituationalAction.CATCH_AND_SHOOT:
            return game.catch_and_shoot(choose_shot(game, None))
        if choice == SituationalAction.HOLD_FOR_LAST_SHOT:
            play = choose("Holding for the last shot. Which play at the end?", play_options(game))
            reveal_matchup(game, play)
            return game.hold_for_last_shot(play, choose_shot(game, play))
        reveal_matchup(game, choice)
        return game.play_offense(choice, choose_shot(game, choice))

    defense_options = [(DEFENSE_LABELS[d], d) for d in DefenseType]
    choice = choose(f"{game.scenario.opponent.abbreviation} ball. Pick a defense:",
                    defense_options + action_options)
    if choice == SituationalAction.FOUL:
        return game.foul()
    if choice == SituationalAction.GO_FOR_STEAL:
        spots = [(f"Jump the {spot}", i) for i, spot in enumerate(simulation.STEAL_SPOTS)]
        return game.go_for_steal(choose("Who has the ball?", spots))
    return game.play_defense(choice)


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def describe_scenario(sc: Scenario) -> str:
    """The opening sentence: who you are, the score, the clock, whose ball."""
    if sc.score_diff < 0:
        score = f"down {-sc.score_diff}"
    elif sc.score_diff > 0:
        score = f"up {sc.score_diff}"
    else:
        score = "tied"
    where = "at home" if sc.user_is_home else "on the road"
    ball = "Your ball." if sc.user_has_ball else "Their ball."
    timeouts = f"{sc.user_timeouts} timeout{'' if sc.user_timeouts == 1 else 's'}"
    return (f"You're {sc.user_team.name}, {score} against {sc.opponent.name} {where} "
            f"with {format_clock(sc.seconds_left)} left and {timeouts}. {ball}")


def shooting_line(team: Team) -> str:
    return (f"  {team.abbreviation}  2P {team.two_pt_pct:.1%}   3P {team.three_pt_pct:.1%}   "
            f"FT {team.ft_pct:.1%}")


def pick_scenario() -> Scenario:
    """Read --daily / --seed from the command line and build that scenario."""
    parser = argparse.ArgumentParser(description="Play Shot Clock in the terminal.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--daily", action="store_true", help="today's scenario, the same for everyone")
    group.add_argument("--seed", type=int, help="a specific scenario, to replay it")
    args = parser.parse_args()

    if args.daily:
        return scenarios.daily_scenario()
    seed = args.seed if args.seed is not None else random.randrange(10_000)
    print(f"(Scenario #{seed}: replay it with  python cli.py --seed {seed})")
    return scenarios.random_scenario(random.Random(seed))


def main() -> None:
    """Set up the game, then loop: scoreboard, one decision, repeat until the buzzer."""
    game = Game(pick_scenario())
    sc = game.scenario
    print("=" * 40)
    print("SHOT CLOCK")
    print("=" * 40)
    print(describe_scenario(sc))
    print("\nSeason shooting:")
    print(shooting_line(sc.user_team))
    print(shooting_line(sc.opponent))

    try:
        while not game.state.is_over:
            show_scoreboard(game)
            print(f"  ▶ {take_turn(game)}")
    except (KeyboardInterrupt, EOFError):
        print("\nGame abandoned.")
        return

    show_scoreboard(game)
    print(f"\nFINAL: {game.result()}")


if __name__ == "__main__":
    main()
