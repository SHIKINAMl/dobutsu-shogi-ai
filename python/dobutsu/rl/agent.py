"""学習したネット＋MCTS で指す AI。ほかのAIと同じく select_move(game) で呼べる。

    from dobutsu.rl.agent import AlphaZeroAgent
    ai = AlphaZeroAgent("runs/alphazero/dobutsu_v1/latest.pt", simulations=200)
"""

from __future__ import annotations

from pathlib import Path

import torch

from .. import Game, Move
from ..agents.base import Agent, MoveInfo
from .encoding import get_spec
from .mcts import BatchMCTS, MCTSConfig
from .net import Evaluator, load_checkpoint


class AlphaZeroAgent(Agent):
    kind = "alphazero"

    def __init__(self, model: str | Path, simulations: int = 200, device: str | None = None) -> None:
        super().__init__()
        device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.net, _ = load_checkpoint(model, device)
        self.model = Path(model)
        self.simulations = simulations
        self.spec = get_spec(self.net.cfg.game)
        self.mcts = BatchMCTS(self.spec, Evaluator(self.net), 1, MCTSConfig())

    @property
    def name(self) -> str:
        return f"alphazero sims={self.simulations}"

    def select_move(self, game: Game) -> Move:
        self.mcts.set_root(0, game.position, game.keys)
        self.mcts.search([0], self.simulations)
        move = self.mcts.best_move(0)
        self.last_info = MoveInfo(score=int(round(self.mcts.root_q(0) * 1000)),
                                  nodes=int(sum(self.mcts.root_visits(0))), pv=[str(move)])
        return move
