"""手加減AI: 完全解析の表をもとに、狙った強さで指す。"""

from __future__ import annotations

import os
import random

from .. import Game, Move, Searcher
from ..perfect import Outcome, get_table, ranked_moves
from .base import Agent, MoveInfo


class TeacherAgent(Agent):
    """確率 accuracy で完全解析の最善手を指し、それ以外は AlphaBeta（深さ depth）の最善手を指す。

    外したときの手は「決めた深さまで読んだ、それらしい手」なので、人が指すミスに近くなる。
    1手読みで外していたころは、外した手の3割ほどが勝ちの局面を手放し、その1割はすぐに負けが決まる悪手だった。
    深さ3まで読むと、勝ちを手放す手は半分以下になり、手放しても負けまで遠い（相手が正しく指し続けないと勝てない）。
    外したときも、すぐに負けが決まる手（2手以内に負け）や千日手で負けになる手は選ばない。
    accuracy=1 なら Perfect、accuracy=0 なら（大きな悪手を除いた）AlphaBeta と同じ強さになる。
    """

    kind = "teacher"

    def __init__(self, accuracy: float = 0.7, depth: int = 3, table_path: str | os.PathLike | None = None,
                 seed: int | None = None) -> None:
        super().__init__()
        if not 0.0 <= accuracy <= 1.0:
            raise ValueError("accuracy must be between 0 and 1")
        if not 1 <= depth <= 8:
            raise ValueError("depth must be between 1 and 8")
        self.accuracy = accuracy
        self.depth = depth
        self.table = get_table(table_path)
        self.rng = random.Random(seed)
        self.searcher = Searcher(18)

    @property
    def name(self) -> str:
        return f"teacher({self.accuracy:.0%},d{self.depth})"

    def reset(self) -> None:
        super().reset()
        self.searcher.clear()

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
            # 「すぐに負けが決まる手」を除いた中で、AlphaBeta の評価値がいちばん高い手（同点ならランダム）
            ok = {mv.move for mv, key in ranked
                  if key != (0, 0) and not (mv.value.outcome == Outcome.LOSS and mv.value.distance <= 2)}
            scores = [(r.move, r.score) for r in self.searcher.analyze_game(game, self.depth) if r.move in ok]
            if scores:
                top_v = max(v for _, v in scores)
                choice = self.rng.choice([m for m, v in scores if v == top_v])
            else:
                choice = self.rng.choice(best)
            kind = "search"
        self.last_info = MoveInfo(pv=[str(choice)])
        self.last_choice_kind = kind
        return choice
