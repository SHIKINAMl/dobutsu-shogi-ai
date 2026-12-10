"""Perfect: 完全解析の表を引いて、つねに最善手を指すAI。"""

from __future__ import annotations

import os
import random

from .. import Game, Move
from ..perfect import Outcome, best_moves, get_table
from .base import Agent, MoveInfo


class PerfectAgent(Agent):
    """勝てる局面では最短で勝ち、負ける局面では最も長く粘る。

    どちらも勝ちに持ち込めない局面では、千日手で負けにならない手を選ぶ。
    同じ良さの手が複数あるときはランダムに選ぶ（seed で再現できる）。
    """

    kind = "perfect"

    def __init__(self, table_path: str | os.PathLike | None = None, seed: int | None = None) -> None:
        super().__init__()
        self.table = get_table(table_path)
        self.rng = random.Random(seed)

    def select_move(self, game: Game) -> Move:
        moves = best_moves(self.table, game)
        if not moves:
            raise ValueError("no legal move")
        v = self.table.probe(game.position)
        score = None
        if v.outcome == Outcome.WIN:
            score = 100000 - v.distance
        elif v.outcome == Outcome.LOSS:
            score = -(100000 - v.distance)
        self.last_info = MoveInfo(score=score)
        return self.rng.choice(moves)
