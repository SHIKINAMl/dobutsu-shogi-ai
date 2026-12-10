"""比較の基準になるAI: Random と Greedy。"""

from __future__ import annotations

import random

from .. import MATE, Game, Move, evaluate, win_for
from .base import Agent, MoveInfo


class RandomAgent(Agent):
    """合法手から一様にランダムに選ぶ。"""

    kind = "random"

    def __init__(self, seed: int | None = None) -> None:
        super().__init__()
        self.seed = seed
        self.rng = random.Random(seed)

    def select_move(self, game: Game) -> Move:
        moves = game.position.legal_moves()
        if not moves:
            raise ValueError("no legal move")
        self.last_info = MoveInfo()
        return self.rng.choice(moves)


class GreedyAgent(Agent):
    """1手だけ先を読み、評価関数がいちばん高い手を選ぶ。同点ならランダム。

    評価関数は「次にライオンを取られる」「トライを止められない」などを見分けるので、
    1手読みでもそれなりに戦える。
    """

    kind = "greedy"

    def __init__(self, seed: int | None = None) -> None:
        super().__init__()
        self.seed = seed
        self.rng = random.Random(seed)

    def move_scores(self, game: Game) -> list[tuple[Move, int]]:
        """合法手それぞれの点数（手番側から見て）。"""
        pos = game.position
        me = pos.side_to_move
        scores = []
        for m in pos.legal_moves():
            if game.would_lose_by_repetition(m):
                v = -MATE  # 千日手で負け
            else:
                child = pos.after(m)
                if child.is_terminal:
                    v = MATE if child.status == win_for(me) else -MATE
                else:
                    v = -evaluate(child)  # 子の評価値は相手から見た値なので符号を反転
            scores.append((m, v))
        return scores

    def select_move(self, game: Game) -> Move:
        scores = self.move_scores(game)
        if not scores:
            raise ValueError("no legal move")
        best = max(v for _, v in scores)
        candidates = [m for m, v in scores if v == best]
        self.last_info = MoveInfo(score=best, depth=1, nodes=len(scores))
        return self.rng.choice(candidates)
