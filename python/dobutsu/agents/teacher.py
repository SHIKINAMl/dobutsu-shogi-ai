"""指導用AI: 完全解析の表をもとに、狙った強さで指す。"""

from __future__ import annotations

import os
import random

from .. import Game, Move
from ..perfect import Outcome, get_table, ranked_moves
from .base import Agent, MoveInfo


class TeacherAgent(Agent):
    """確率 accuracy で最善手を指し、それ以外はランダムに指す。

    ランダムに指すときも、ライオンをただで取られる手（1手で負けが決まる手）や
    千日手で負けになる手は選ばない。accuracy=1 なら Perfect と同じ強さになる。
    """

    kind = "teacher"

    def __init__(self, accuracy: float = 0.7, table_path: str | os.PathLike | None = None,
                 seed: int | None = None) -> None:
        super().__init__()
        if not 0.0 <= accuracy <= 1.0:
            raise ValueError("accuracy must be between 0 and 1")
        self.accuracy = accuracy
        self.table = get_table(table_path)
        self.rng = random.Random(seed)

    @property
    def name(self) -> str:
        return f"teacher({self.accuracy:.0%})"

    def select_move(self, game: Game) -> Move:
        ranked = ranked_moves(self.table, game)
        if not ranked:
            raise ValueError("no legal move")
        top = ranked[0][1]
        best = [mv.move for mv, key in ranked if key == top]
        if self.rng.random() < self.accuracy:
            choice = self.rng.choice(best)
            kind = "best"
        else:
            # 「すぐに負けが決まる手」以外からランダムに
            ok = [mv.move for mv, key in ranked
                  if key != (0, 0) and not (mv.value.outcome == Outcome.LOSS and mv.value.distance <= 2)]
            choice = self.rng.choice(ok or best)
            kind = "random"
        self.last_info = MoveInfo(pv=[str(choice)])
        self.last_choice_kind = kind
        return choice
