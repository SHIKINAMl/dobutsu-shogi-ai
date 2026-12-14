"""AlphaZero型の MCTS（C++ 版）を Python から使うための薄い包み。

木の操作（選択・展開・値の伝播・千日手の判定・入力の作成）はすべて C++（core/include/rl/mcts.hpp）で行い、
Python はネットの計算（PyTorch・GPU）だけを受け持つ。1回の探索は次のくり返し：

    core.begin(trees, simulations, add_noise)
    while True:
        obs = core.gather()          # C++: 各木で葉まで下り、評価待ちの葉の入力をまとめて返す
        if len(obs) == 0: break
        logits, values = evaluate(obs)   # Python: ネットにまとめて通す（GPU）
        core.scatter(logits, values)     # C++: 葉を展開して、値を root まで戻す

木ごとに読み終わる時期は違ってよい。自己対戦では step() が返す「読み終わった木」からすぐ手を指し、
begin() で次の探索に入れる（全部の木がそろうのを待たないので、ネットに送る局面の数が減らない）。

読みやすい Python の参照実装は mcts_ref.py にある（同じ計算をする）。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .. import _core
from .encoding import GameSpec

# (obs: (B, planes, rows, cols) float32) -> (logits (B, num_actions), value (B,))
EvalFn = Callable[[np.ndarray], tuple[np.ndarray, np.ndarray]]


@dataclass
class MCTSConfig:
    c_puct: float = 1.5
    fpu_reduction: float = 0.2     # まだ読んでいない手の価値 = その局面の平均価値 - これ
    dirichlet_alpha: float = 0.6   # 合法手が10前後なので、AlphaZero（チェス 0.3）より大きめ
    noise_fraction: float = 0.25
    repetition_limit: int = 3
    solver: bool = False           # MCTS-Solver（勝ち負けが確定した局面を確定した値で扱う。対局用。学習では使わない）


def core_module(spec: GameSpec) -> Any:
    return _core if spec.name == "dobutsu" else _core.kyoto


class BatchMCTS:
    """num_trees 本の探索木。木の番号（0〜num_trees-1）で指定して使う。"""

    def __init__(self, spec: GameSpec, evaluate: EvalFn, num_trees: int, cfg: MCTSConfig | None = None,
                 seed: int = 0, threads: int = 1) -> None:
        cfg = cfg or MCTSConfig()
        self.spec = spec
        self.evaluate = evaluate
        self.cfg = cfg
        self.core = core_module(spec).MCTS(
            num_trees, c_puct=cfg.c_puct, fpu_reduction=cfg.fpu_reduction, dirichlet_alpha=cfg.dirichlet_alpha,
            noise_fraction=cfg.noise_fraction, repetition_limit=cfg.repetition_limit, seed=seed, threads=threads,
            solver=cfg.solver)
        self.evals = 0          # ネットに通した局面の数
        self.eval_calls = 0     # ネットを呼んだ回数

    def set_root(self, tree: int, pos: Any, history: Iterable[int] | None = None) -> None:
        self.core.set_root(tree, pos, list(history) if history is not None else [])

    def advance(self, tree: int, action: int) -> None:
        self.core.advance(tree, int(action))

    def begin(self, trees: Sequence[int], simulations: int, add_noise: bool = False) -> None:
        """trees を読む対象に加える（ほかの木の探索は続く）。"""
        self.core.begin(list(trees), simulations, add_noise)

    def step(self) -> list[int]:
        """葉を集めてネットに通し、木に戻す（1回分）。読み終わった木の番号を返す。"""
        obs = self.core.gather()
        if len(obs):
            logits, values = self.evaluate(obs)
            self.core.scatter(logits, values)
            self.evals += len(obs)
            self.eval_calls += 1
        return self.core.take_finished()

    def search(self, trees: Sequence[int], simulations: int, add_noise: bool = False) -> None:
        """各木の root の訪問回数が simulations になるまで読む（使い回した木の訪問回数も数える）。"""
        self.core.begin(list(trees), simulations, add_noise)
        while self.core.has_active:
            self.step()
        self.core.take_finished()

    def best_move(self, tree: int) -> Any:
        """最多訪問の手（同数なら事前確率の高い手）。"""
        a = self.core.choose([tree], [0.0])[0]
        moves, actions = self.core.root_moves(tree), self.core.root_actions(tree)
        return moves[actions.index(a)]

    def __getattr__(self, name: str) -> Any:
        # root_obs・policies・choose・root_moves・root_visits・root_q などは C++ のものをそのまま使う
        return getattr(self.core, name)
