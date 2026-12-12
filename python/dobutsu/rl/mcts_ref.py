"""AlphaZero型の MCTS（PUCT）の参照実装（Python）。たくさんの探索木をまとめて進める。

学習で使うのは C++ 版（core/include/rl/mcts.hpp、Python からは rl/mcts.py の BatchMCTS）。
こちらは読みやすさのための参照実装で、C++ 版と同じ計算をする（テストで訪問回数が一致することを確かめる）。
速さは C++ 版のおよそ数十分の一。

1回のラウンドで、各木から葉を1つずつ選び、まだ評価していない葉をまとめてネットに通す
（GPU には大きなまとまりで送るほうが速い）。自己対戦の並列対局・評価の局面集・1局の対局で同じものを使う。

値はすべて「その局面の手番側から見て」-1〜1。
千日手は、対局の履歴（Game.keys）と木の中の手順を合わせて数え、同じ局面がこの回数目に現れたら
その局面を作った側の負けとする（Game と同じ規則）。
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

import numpy as np

from .. import Color, Status
from .encoding import GameSpec, encode, legal_actions
from .mcts import EvalFn, MCTSConfig


class Node:
    __slots__ = ("pos", "key", "terminal", "value", "moves", "actions", "prior", "N", "W", "children", "v_net",
                 "w_sum")

    def __init__(self, pos: Any) -> None:
        self.pos = pos
        self.key = pos.key()
        self.terminal = False
        self.value = 0.0          # 終局のときの価値（手番側から見て）
        self.moves: list[Any] | None = None   # None なら未展開
        self.actions: np.ndarray | None = None
        self.prior: np.ndarray | None = None
        self.N: np.ndarray | None = None
        self.W: np.ndarray | None = None      # 子に進んだときの価値の合計（この局面の手番側から見て）
        self.children: list[Node | None] | None = None
        self.v_net = 0.0
        self.w_sum = 0.0  # W の合計。訪問のたびに足す（C++ 版と同じ順で足して、丸め誤差までそろえる）

    @property
    def expanded(self) -> bool:
        return self.moves is not None

    def visit_counts(self) -> np.ndarray:
        return self.N if self.N is not None else np.zeros(0, dtype=np.float64)

    def q(self) -> float:
        n = self.N.sum() if self.N is not None else 0
        return float(self.w_sum / n) if n else self.v_net


def _terminal_value(pos: Any) -> float | None:
    """終局なら、手番側から見た価値。"""
    s = pos.status
    if s == Status.ONGOING:
        return None
    winner = Color.SENTE if s == Status.SENTE_WIN else Color.GOTE
    return 1.0 if winner == pos.side_to_move else -1.0


class Tree:
    """1つの探索木。root は対局の今の局面、history はそこまでの局面キー（root を含む）。"""

    def __init__(self, pos: Any, history: Iterable[int] | None = None) -> None:
        self.root = Node(pos)
        self.hist = Counter(history if history is not None else [self.root.key])
        tv = _terminal_value(pos)
        if tv is not None:
            self.root.terminal, self.root.value = True, tv

    def advance(self, index: int, history: Iterable[int]) -> None:
        """root の index 番目の手を指した後の局面を新しい root にする（読んだ木を使い回す）。"""
        child = self.root.children[index] if self.root.children else None
        if child is None:
            child = Node(self.root.pos.after(self.root.moves[index]))
            tv = _terminal_value(child.pos)
            if tv is not None:
                child.terminal, child.value = True, tv
        self.root = child
        self.hist = Counter(history)


class MCTS:
    def __init__(self, spec: GameSpec, evaluate: EvalFn, cfg: MCTSConfig | None = None,
                 rng: np.random.Generator | None = None) -> None:
        self.spec = spec
        self.evaluate = evaluate
        self.cfg = cfg or MCTSConfig()
        self.rng = rng or np.random.default_rng()

    # ---- 展開 ----
    def _expand(self, node: Node, logits: np.ndarray, value: float) -> None:
        moves, actions = legal_actions(self.spec, node.pos)
        node.moves, node.actions = moves, actions
        k = len(moves)
        if k == 0:  # 指す手がない（通常は status で終局になっている）
            node.terminal, node.value = True, -1.0
            return
        z = logits[actions].astype(np.float64)  # C++ 版と同じく倍精度で
        z = np.exp(z - z.max())
        node.prior = z / z.sum()
        node.N = np.zeros(k, dtype=np.float64)
        node.W = np.zeros(k, dtype=np.float64)
        node.children = [None] * k
        node.v_net = float(value)

    def _evaluate_nodes(self, nodes: list[Node]) -> np.ndarray:
        if not nodes:
            return np.zeros(0, dtype=np.float32)
        obs = np.stack([encode(self.spec, n.pos) for n in nodes])
        logits, values = self.evaluate(obs)
        for n, lg, v in zip(nodes, logits, values):
            self._expand(n, lg, v)
        return values

    def add_noise(self, node: Node) -> None:
        if node.prior is None or len(node.prior) < 2:
            return
        noise = self.rng.dirichlet([self.cfg.dirichlet_alpha] * len(node.prior))
        f = self.cfg.noise_fraction
        node.prior = (1 - f) * node.prior + f * noise

    # ---- 選択 ----
    def _select_child(self, node: Node) -> int:
        n, w = node.N, node.W
        total = n.sum()
        fpu = (node.w_sum / total if total else node.v_net) - self.cfg.fpu_reduction
        q = np.where(n > 0, w / np.maximum(n, 1), fpu)
        u = self.cfg.c_puct * node.prior * (math.sqrt(total + 1) / (1 + n))
        return int(np.argmax(q + u))

    def _child(self, tree: Tree, node: Node, i: int, path_keys: list[int]) -> Node:
        child = node.children[i]
        if child is None:
            child = Node(node.pos.after(node.moves[i]))
            tv = _terminal_value(child.pos)
            if tv is not None:
                child.terminal, child.value = True, tv
            elif self.cfg.repetition_limit > 0:
                count = tree.hist[child.key] + path_keys.count(child.key)
                if count + 1 >= self.cfg.repetition_limit:
                    # この局面を作った側（親の手番）の負け = 子の手番側の勝ち
                    child.terminal, child.value = True, 1.0
            node.children[i] = child
        return child

    def _select_leaf(self, tree: Tree) -> tuple[Node, list[tuple[Node, int]]]:
        node = tree.root
        path: list[tuple[Node, int]] = []
        path_keys: list[int] = []
        while node.expanded and not node.terminal:
            i = self._select_child(node)
            path.append((node, i))
            node = self._child(tree, node, i, path_keys)
            path_keys.append(node.key)
        return node, path

    @staticmethod
    def _backup(path: list[tuple[Node, int]], value: float) -> None:
        v = value
        for node, i in reversed(path):
            v = -v
            node.N[i] += 1
            node.W[i] += v
            node.w_sum += v

    # ---- 探索 ----
    def search(self, trees: list[Tree], simulations: int, add_noise: bool = False) -> None:
        """各木の root の訪問回数が simulations になるまで読む（使い回した木の訪問回数も数える）。"""
        roots = [t.root for t in trees if not t.root.terminal and not t.root.expanded]
        self._evaluate_nodes(roots)
        active = [t for t in trees if not t.root.terminal]
        if add_noise:
            for t in active:
                self.add_noise(t.root)
        while True:
            active = [t for t in active if t.root.N.sum() < simulations]
            if not active:
                break
            leaves: list[tuple[Node, list[tuple[Node, int]]]] = []
            for t in active:
                node, path = self._select_leaf(t)
                if node.terminal:
                    self._backup(path, node.value)
                else:
                    leaves.append((node, path))
            if leaves:
                # 同じ葉が2回選ばれることはない（1つの木から1つずつ）
                values = self._evaluate_nodes([n for n, _ in leaves])
                for (node, path), v in zip(leaves, values):
                    self._backup(path, -1.0 if node.terminal else float(v))


def visit_policy(spec: GameSpec, node: Node) -> np.ndarray:
    """root の訪問回数の割合を、行動番号の長さの配列にする（学習の方策の目標）。"""
    pi = np.zeros(spec.num_actions, dtype=np.float32)
    n = node.N
    if n is not None and n.sum() > 0:
        pi[node.actions] = n / n.sum()
    return pi


def choose_index(node: Node, temperature: float, rng: np.random.Generator) -> int:
    """訪問回数から手を選ぶ。temperature=0 なら最多訪問（同数なら事前確率の高い手）。"""
    n = node.N
    if temperature <= 1e-6:
        best = np.flatnonzero(n == n.max())
        return int(best[np.argmax(node.prior[best])]) if len(best) > 1 else int(best[0])
    p = n ** (1.0 / temperature)
    return int(rng.choice(len(n), p=p / p.sum()))
