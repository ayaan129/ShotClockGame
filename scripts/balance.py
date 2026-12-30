"""
Balance check: play thousands of random scenarios with fixed strategies.

    python scripts/balance.py            # 10,000 games per strategy
    python scripts/balance.py -n 2000    # quicker

Good balance: smart play wins clearly more than random play, no single
dumb strategy wins everything, and big deficits are hard but not hopeless.
"""

import argparse
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine import probability, simulation  # noqa: E402
from engine.game import Game  # noqa: E402
from engine.models import DefenseType, PlayType, ShotType, SituationalAction  # noqa: E402
from engine.scenarios import random_scenario  # noqa: E402

NEED_THREE_SECONDS = 30


def user_shot_pct(game: Game, play: PlayType, shot: ShotType) -> float:
    return game.shot_chance(play, shot)


def best_offense(game: Game, shots=tuple(ShotType)) -> tuple[PlayType, ShotType]:
    """The play + shot with the most expected points, as the user sees it."""
    def value(option):
        play, shot = option
        return (1 - probability.turnover_probability(play)) * user_shot_pct(game, play, shot) * shot.value
    return max(((p, s) for p in PlayType for s in shots), key=value)


# ---------------------------------------------------------------------------
# Strategies: each takes one turn
# ---------------------------------------------------------------------------

def random_strategy(game: Game, rng: random.Random) -> None:
    if game.state.user_has_ball:
        game.play_offense(rng.choice(list(PlayType)), rng.choice(list(ShotType)))
    else:
        game.play_defense(rng.choice(list(DefenseType)))


def fixed(play: PlayType, shot: ShotType, defense: DefenseType):
    """A strategy that always calls the same play, shot and defense."""
    def strategy(game: Game, rng: random.Random) -> None:
        if game.state.user_has_ball:
            game.play_offense(play, shot)
        else:
            game.play_defense(defense)
    return strategy


def smart_strategy(game: Game, rng: random.Random) -> None:
    """Roughly what a good player does after a few games."""
    s, sc = game.state, game.scenario
    actions = game.available_situational_actions()
    need_three = -3 <= s.score_diff <= -3 and s.seconds_left <= NEED_THREE_SECONDS
    need_points_fast = s.score_diff < 0 and s.seconds_left <= NEED_THREE_SECONDS

    if s.user_has_ball:
        if SituationalAction.HOLD_FOR_LAST_SHOT in actions:
            game.hold_for_last_shot(*best_offense(game))
            return
        if SituationalAction.CATCH_AND_SHOOT in actions:
            game.catch_and_shoot(ShotType.THREE if need_three else ShotType.TWO)
            return
        if need_points_fast and SituationalAction.TIMEOUT in actions:
            game.use_timeout()
            return
        shots = (ShotType.THREE,) if need_three else tuple(ShotType)
        play, shot = best_offense(game, shots)
        if need_points_fast:   # no time for a long set
            play = min(PlayType, key=lambda p: simulation.CLOCK_USAGE[p][1]) \
                if play == PlayType.RUN_A_SET else play
        game.play_offense(play, shot)
        return

    if need_points_fast and SituationalAction.FOUL in actions and s.score_diff >= -3:
        game.foul()
        return
    if need_points_fast and s.score_diff < -3:
        game.go_for_steal(rng.randrange(len(simulation.STEAL_SPOTS)))
        return
    # Guard what the opponent likes to shoot (learned over a few games).
    _, their_shot = simulation.choose_opponent_play(
        sc.opponent, sc.user_team, not sc.user_is_home, -s.score_diff, s.seconds_left,
        random.Random(0),   # their favourite, without the 30% randomness
    )
    game.play_defense(DefenseType.ZONE if their_shot == ShotType.TWO else DefenseType.PREVENT_THREES)


STRATEGIES = {
    "smart": smart_strategy,
    "random": random_strategy,
    "always iso + 3, zone": fixed(PlayType.ISOLATION, ShotType.THREE, DefenseType.ZONE),
    "always set + 2, zone": fixed(PlayType.RUN_A_SET, ShotType.TWO, DefenseType.ZONE),
    "always p&r + 2, pressure": fixed(PlayType.PICK_AND_ROLL, ShotType.TWO, DefenseType.MAN_PRESSURE),
}


def run(strategy, n: int) -> tuple[Counter, dict[int, Counter]]:
    """Play n games with one strategy. Seeds are fixed, so every strategy faces
    the exact same n scenarios and runs are repeatable."""
    results, by_diff = Counter(), defaultdict(Counter)
    for seed in range(n):
        scenario = random_scenario(random.Random(seed))
        game = Game(scenario, random.Random(seed + 1_000_000))
        rng = random.Random(seed + 2_000_000)
        while not game.state.is_over:
            strategy(game, rng)
        results[game.result()] += 1
        by_diff[scenario.score_diff][game.result()] += 1
    return results, by_diff


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", type=int, default=10_000, help="games per strategy")
    args = parser.parse_args()

    diffs = None
    rows = []
    for name, strategy in STRATEGIES.items():
        results, by_diff = run(strategy, args.n)
        diffs = diffs or sorted(by_diff)
        win = results["WIN"] / args.n
        rows.append((name, win, by_diff))
        print(f"{name:<26} win {win:6.1%}   tie {results['PUSH'] / args.n:5.1%}")

    print("\nWin rate by starting score (from your side):")
    print(f"{'':<26}" + "".join(f"{d:>6}" for d in diffs))
    for name, _, by_diff in rows:
        cells = "".join(f"{by_diff[d]['WIN'] / max(1, sum(by_diff[d].values())):>6.0%}" for d in diffs)
        print(f"{name:<26}{cells}")


if __name__ == "__main__":
    main()
