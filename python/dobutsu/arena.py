"""AI同士の対局と対戦成績。

    uv run python -m dobutsu.arena alphabeta greedy -n 100
    uv run python -m dobutsu.arena alphabeta:depth=6 alphabeta:depth=2 -n 50 --opening 4
"""

from __future__ import annotations

import argparse
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from . import Color, EndReason, Game, Position, Status
from .agents import Agent, create_agent

# 千日手が負けなので対局は必ず終わるが、念のため上限を設ける（達したら引き分け扱い）
DEFAULT_MAX_PLIES = 400


@dataclass
class GameRecord:
    sente: str
    gote: str
    result: Status
    reason: EndReason
    moves: list[str]
    seconds: float

    @property
    def plies(self) -> int:
        return len(self.moves)


@dataclass
class MatchResult:
    a: str
    b: str
    a_wins: int = 0
    b_wins: int = 0
    draws: int = 0
    reasons: dict[str, int] = field(default_factory=dict)
    records: list[GameRecord] = field(default_factory=list)

    @property
    def games(self) -> int:
        return self.a_wins + self.b_wins + self.draws

    @property
    def a_score(self) -> float:
        """a の勝率（引き分けは0.5勝）。"""
        return (self.a_wins + 0.5 * self.draws) / self.games if self.games else 0.0

    def summary(self) -> str:
        reasons = ", ".join(f"{k}: {v}" for k, v in sorted(self.reasons.items()))
        return (
            f"{self.a} vs {self.b}: {self.a_wins} - {self.b_wins} (draws {self.draws}) "
            f"/ {self.games} games, {self.a} score {self.a_score:.1%}  [{reasons}]"
        )


def play_game(
    sente: Agent,
    gote: Agent,
    *,
    start: Position | None = None,
    opening: list[str] | None = None,
    max_plies: int = DEFAULT_MAX_PLIES,
) -> GameRecord:
    """1局指す。opening の手順を指してから AI に任せる。"""
    game = Game(start or Position.initial())
    for mv in opening or []:
        game.play(mv)
    sente.reset()
    gote.reset()
    t0 = time.perf_counter()
    while not game.is_over and game.ply < max_plies:
        agent = sente if game.position.side_to_move == Color.SENTE else gote
        game.play(agent.select_move(game))
    return GameRecord(
        sente=sente.name,
        gote=gote.name,
        result=game.result,
        reason=game.end_reason,
        moves=[str(m) for m in game.moves],
        seconds=time.perf_counter() - t0,
    )


def _gives_immediate_win(pos: Position) -> bool:
    """手番側が次の1手で勝てる（ライオンを取れる・相手のトライが止まらない）か。"""
    return any(pos.after(m).is_terminal for m in pos.legal_moves()) or pos.is_terminal


def random_opening(rng: random.Random, plies: int) -> list[str]:
    """ランダムな序盤の手順（同じAI同士でも毎局ちがう対局にするため）。

    ライオンをただで取られる手など、すぐに勝負が決まる手は選ばない。
    （そうしないと、AIの強さではなく序盤の運で勝敗が決まってしまう）
    """
    while True:
        game = Game()
        moves = []
        for _ in range(plies):
            candidates = [m for m in game.position.legal_moves()
                          if not _gives_immediate_win(game.position.after(m))]
            if not candidates:
                break
            mv = rng.choice(candidates)
            game.play(mv)
            moves.append(str(mv))
        if len(moves) == plies and not _gives_immediate_win(game.position):
            return moves


def run_match(
    make_a: Callable[[], Agent],
    make_b: Callable[[], Agent],
    games: int,
    *,
    opening_plies: int = 2,
    seed: int = 0,
    max_plies: int = DEFAULT_MAX_PLIES,
    on_game: Callable[[int, GameRecord], None] | None = None,
) -> MatchResult:
    """a と b を games 局対戦させる。同じ序盤で先手・後手を入れ替えて2局ずつ指す。"""
    rng = random.Random(seed)
    a, b = make_a(), make_b()
    match = MatchResult(a.name, b.name)
    opening: list[str] = []
    for i in range(games):
        if i % 2 == 0:
            opening = random_opening(rng, opening_plies)
        a_is_sente = i % 2 == 0
        sente, gote = (a, b) if a_is_sente else (b, a)
        rec = play_game(sente, gote, opening=opening, max_plies=max_plies)
        match.records.append(rec)
        if rec.result == Status.ONGOING:
            match.draws += 1
            key = "max plies"
        else:
            sente_won = rec.result == Status.SENTE_WIN
            if sente_won == a_is_sente:
                match.a_wins += 1
            else:
                match.b_wins += 1
            key = rec.reason.name.lower()
        match.reasons[key] = match.reasons.get(key, 0) + 1
        if on_game:
            on_game(i, rec)
    return match


def parse_agent_spec(spec: str) -> Callable[[], Agent]:
    """"alphabeta:depth=6,time_limit=0.5" の形から AI を作る関数を返す。"""
    kind, _, rest = spec.partition(":")
    params: dict[str, object] = {}
    for item in filter(None, rest.split(",")):
        key, _, value = item.partition("=")
        params[key] = _parse_value(value)
    return lambda: create_agent(kind, **params)


def _parse_value(text: str) -> object:
    if text.lower() in ("true", "false"):
        return text.lower() == "true"
    for cast in (int, float):
        try:
            return cast(text)
        except ValueError:
            pass
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description="AI同士を対戦させる")
    parser.add_argument("a", help='AI の指定（例: "alphabeta:depth=6"）')
    parser.add_argument("b", help='AI の指定（例: "greedy"）')
    parser.add_argument("-n", "--games", type=int, default=20)
    parser.add_argument("--opening", type=int, default=2, help="ランダムに指す序盤の手数")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    def show(i: int, rec: GameRecord) -> None:
        if args.verbose:
            print(f"#{i + 1:3d} {rec.sente} vs {rec.gote}: {rec.result.name} by {rec.reason.name} "
                  f"in {rec.plies} plies ({rec.seconds:.2f}s)")

    t0 = time.perf_counter()
    match = run_match(parse_agent_spec(args.a), parse_agent_spec(args.b), args.games,
                      opening_plies=args.opening, seed=args.seed, on_game=show)
    print(match.summary())
    print(f"total {time.perf_counter() - t0:.1f}s")


if __name__ == "__main__":
    main()
