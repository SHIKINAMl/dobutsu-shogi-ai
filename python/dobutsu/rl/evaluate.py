"""学習したネットを、完全解析の「正解」と比べる（動物将棋）。

tools/eval_agreement.py と同じ物差し：
  最善手一致率   完全解析の最善手（勝ちは最短・負けは最長）のどれかを選んだ割合
  勝敗を保つ率   勝ち（または決着しない）局面で、その結果を失わない手を選んだ割合
1手で勝てる局面は除く。局面は初期局面からランダムに 0〜40 手進めて作る。

加えて、価値の当たり具合として、勝ち・負けの局面で価値の符号が合っている割合も出す。
"""

from __future__ import annotations

import random
from dataclasses import dataclass

import numpy as np

from .. import Game, Position
from ..perfect import Outcome, get_table, ranked_moves
from .encoding import encode, get_spec, legal_actions
from .mcts import BatchMCTS, EvalFn, MCTSConfig


@dataclass
class EvalSet:
    positions: list[Position]
    best: list[set[str]]       # 最善手
    same: list[set[str]]       # 結果が同じ手
    winnable: list[bool]       # 勝ちか決着しない局面
    outcome: list[int]         # 手番側から見て 勝ち 1・負け -1・決着しない 0


def sample_positions(n: int, seed: int) -> list[Position]:
    rng = random.Random(seed)
    out: list[Position] = []
    while len(out) < n:
        p = Position.initial()
        for _ in range(rng.randint(0, 40)):
            if p.is_terminal:
                break
            p = p.after(rng.choice(p.legal_moves()))
        if not p.is_terminal:
            out.append(p)
    return out


def build_eval_set(n: int, seed: int = 12345) -> EvalSet:
    table = get_table()
    es = EvalSet([], [], [], [], [])
    rng_seed = seed
    while len(es.positions) < n:
        for p in sample_positions(n, rng_seed):
            if len(es.positions) >= n:
                break
            ranked = ranked_moves(table, Game(p))
            top = ranked[0][1]
            if top == (3, -1):  # 1手で勝てる
                continue
            es.positions.append(p)
            es.best.append({str(mv.move) for mv, r in ranked if r == top})
            es.same.append({str(mv.move) for mv, r in ranked if r[0] == top[0]})
            es.winnable.append(top[0] >= 2)
            v = table.probe(p)
            es.outcome.append(1 if v.outcome == Outcome.WIN else -1 if v.outcome == Outcome.LOSS else 0)
        rng_seed += 7919
    return es


def _rates(es: EvalSet, chosen: list[str]) -> tuple[float, float]:
    best = sum(m in b for m, b in zip(chosen, es.best)) / len(chosen)
    keep_n = sum(es.winnable)
    keep = sum(m in s for m, s, w in zip(chosen, es.same, es.winnable) if w)
    return best, keep / max(keep_n, 1)


def evaluate_policy(es: EvalSet, evaluate: EvalFn, batch: int = 1024) -> dict[str, float]:
    """読まずに、方策のいちばん高い手を指したときの成績と、価値の符号の正しさ。"""
    spec = get_spec("dobutsu")
    chosen: list[str] = []
    values: list[float] = []
    for i in range(0, len(es.positions), batch):
        ps = es.positions[i:i + batch]
        logits, v = evaluate(np.stack([encode(spec, p) for p in ps]))
        for p, lg in zip(ps, logits):
            moves, actions = legal_actions(spec, p)
            chosen.append(str(moves[int(np.argmax(lg[actions]))]))
        values.extend(v.tolist())
    best, keep = _rates(es, chosen)
    decided = [(v, o) for v, o in zip(values, es.outcome) if o != 0]
    sign = sum((v > 0) == (o > 0) for v, o in decided) / max(len(decided), 1)
    return {"policy_best": best, "policy_keep": keep, "value_sign": sign}


def evaluate_mcts(es: EvalSet, evaluate: EvalFn, simulations: int, cfg: MCTSConfig | None = None,
                  limit: int | None = None) -> dict[str, float]:
    """MCTS で simulations 回読んで指したときの成績（局面は千日手の履歴なしで読む）。"""
    spec = get_spec("dobutsu")
    sub = EvalSet(*(getattr(es, f)[:limit] for f in ("positions", "best", "same", "winnable", "outcome"))) \
        if limit else es
    mcts = BatchMCTS(spec, evaluate, len(sub.positions), cfg)
    for i, p in enumerate(sub.positions):
        mcts.set_root(i, p)
    ids = list(range(len(sub.positions)))
    mcts.search(ids, simulations)
    chosen = [str(mcts.best_move(i)) for i in ids]
    best, keep = _rates(sub, chosen)
    return {f"mcts{simulations}_best": best, f"mcts{simulations}_keep": keep}
