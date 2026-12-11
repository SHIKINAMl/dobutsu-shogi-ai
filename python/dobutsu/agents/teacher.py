"""手加減AI: 完全解析の表をもとに、狙った強さで指す。"""

from __future__ import annotations

import os
import random

from .. import Game, Move
from ..perfect import Outcome, get_table, ranked_moves
from .base import Agent, MoveInfo
from .simple import GreedyAgent


class TeacherAgent(Agent):
    """確率 accuracy で完全解析の最善手を指し、それ以外は1手読み（GreedyAgent）で指す。

    でたらめな手ではなく「1手先だけを見た、それらしい手」で間違えるので、人が指すミスに近くなる。
    1手読みで選ぶときも、すぐに負けが決まる手（2手以内に負け）や千日手で負けになる手は選ばない。
    accuracy=1 なら Perfect、accuracy=0 なら（大きな悪手を除いた）1手読みと同じ強さになる。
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
        self.greedy = GreedyAgent(seed)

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
            # 「すぐに負けが決まる手」を除いた中で、1手読みの点数がいちばん高い手（同点ならランダム）
            ok = {mv.move for mv, key in ranked
                  if key != (0, 0) and not (mv.value.outcome == Outcome.LOSS and mv.value.distance <= 2)}
            scores = [(m, v) for m, v in self.greedy.move_scores(game) if m in ok]
            if scores:
                top_v = max(v for _, v in scores)
                choice = self.rng.choice([m for m, v in scores if v == top_v])
            else:
                choice = self.rng.choice(best)
            kind = "greedy"
        self.last_info = MoveInfo(pv=[str(choice)])
        self.last_choice_kind = kind
        return choice
