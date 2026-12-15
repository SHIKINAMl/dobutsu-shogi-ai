"""純粋な MCTS（ネットを使わない）。C++ の core/include/rl/pure_mcts.hpp を呼ぶ。

強化学習AIと同じ木の探索（PUCT・MCTS-Solver）で、ネットの代わりに、でたらめな対局（プレイアウト）の
勝ち負けで局面を評価する。学習が要らず、ネットの「直感」が何を足しているかを比べるための AI。
"""

from __future__ import annotations

from typing import Any

from .. import _core
from .base import Agent, MoveInfo


class PureMCTSAgent(Agent):
    kind = "mcts"

    def __init__(self, simulations: int = 1000, playouts: int = 4, seed: int = 0, game: str = "dobutsu",
                 time_limit: float = 0.0, solver: bool = True) -> None:
        super().__init__()
        self.simulations = max(1, int(simulations))
        self.playouts = max(1, int(playouts))
        self.seed = seed
        self.time_limit = float(time_limit)
        self.solver = bool(solver)
        self._search = _core.kyoto.pure_mcts_search if game == "kyoto" else _core.pure_mcts_search

    @property
    def name(self) -> str:
        extra = "" if self.solver else ",solver=off"
        if self.time_limit > 0:
            return f"mcts({self.time_limit:g}s{extra})"
        return f"mcts(sims={self.simulations},po={self.playouts}{extra})"

    def select_move(self, game: Any) -> Any:
        r = self._search(game.position, list(game.keys), self.simulations, self.seed, self.time_limit,
                         self.solver, self.playouts)
        self.seed += 1  # 毎手同じ乱数にならないように
        self.last_info = MoveInfo(score=int(round(r["q"] * 1000)), nodes=int(r["visits"]), pv=[str(m) for m in r["pv"]],
                                  win_in=int(r["dist"]) if r["proof"] == 1 else None)
        return r["move"]
