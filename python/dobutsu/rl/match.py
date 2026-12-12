"""動物将棋・京都将棋のどちらでも使える、AI同士の対局。

dobutsu.arena は動物将棋の Game を使うので、強化学習の評価（とくに完全解析の表がない京都将棋）ではこちらを使う。
同じ序盤（ランダムな opening_plies 手）で先手・後手を入れ替えて2局ずつ指す。

    from dobutsu.rl.match import make_agent, play_match
    r = play_match("kyoto", lambda: AlphaZeroAgent(path, 128), make_agent("kyoto", "alphabeta:depth=4"), 20)
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .. import Color, Status
from ..agents.base import Agent
from .encoding import get_spec


@dataclass
class MatchSummary:
    a_wins: int = 0
    b_wins: int = 0
    draws: int = 0
    reasons: dict[str, int] = field(default_factory=dict)
    plies: list[int] = field(default_factory=list)

    @property
    def games(self) -> int:
        return self.a_wins + self.b_wins + self.draws

    @property
    def a_score(self) -> float:
        return (self.a_wins + 0.5 * self.draws) / self.games if self.games else 0.0

    def __str__(self) -> str:
        return f"{self.a_wins}-{self.b_wins}-{self.draws}"


def _parse_value(text: str) -> Any:
    if text.lower() in ("true", "false"):
        return text.lower() == "true"
    for cast in (int, float):
        try:
            return cast(text)
        except ValueError:
            pass
    return text


def make_agent(game: str, spec: str) -> Callable[[], Agent]:
    """"alphabeta:depth=4" の形から、そのゲームの AI を作る関数を返す。"""
    kind, _, rest = spec.partition(":")
    params = {k: _parse_value(v) for k, _, v in (item.partition("=") for item in filter(None, rest.split(",")))}
    if game == "kyoto":
        from ..kyoto.agents import create_agent
    else:
        from ..agents import create_agent
    return lambda: create_agent(kind, **params)


def play_match(game: str, make_a: Callable[[], Agent], make_b: Callable[[], Agent], games: int, *,
               opening_plies: int = 2, seed: int = 0, max_plies: int = 300) -> MatchSummary:
    spec = get_spec(game)
    rng = random.Random(seed)
    a, b = make_a(), make_b()
    out = MatchSummary()
    opening: list[Any] = []
    for i in range(games):
        if i % 2 == 0:
            while True:  # 序盤の数手で終わってしまう手順は選び直す
                g = spec.game_cls()
                opening = []
                for _ in range(opening_plies):
                    if g.is_over:
                        break
                    m = rng.choice(g.position.legal_moves())
                    g.play(m)
                    opening.append(m)
                if not g.is_over:
                    break
        a_is_sente = i % 2 == 0
        a.reset()
        b.reset()
        g = spec.game_cls()
        for m in opening:
            g.play(m)
        while not g.is_over and g.ply < max_plies:
            sente_to_move = g.position.side_to_move == Color.SENTE
            ai = a if sente_to_move == a_is_sente else b
            g.play(ai.select_move(g))
        out.plies.append(g.ply)
        if g.result == Status.ONGOING:
            out.draws += 1
            key = "max plies"
        else:
            if (g.result == Status.SENTE_WIN) == a_is_sente:
                out.a_wins += 1
            else:
                out.b_wins += 1
            key = str(g.end_reason).split(".")[-1].lower()
        out.reasons[key] = out.reasons.get(key, 0) + 1
    return out
