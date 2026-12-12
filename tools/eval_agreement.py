"""各AIが、完全解析の「正解」とどれだけ同じ手を選ぶかを測る。

初期局面からランダムに進めた局面集で、次の2つを数える。
  最善手一致率      完全解析の最善手（勝ちは最短・負けは最長）のどれかを選んだ割合
  勝敗を保つ率      勝ち（または決着しない）局面で、その結果を失わない手を選んだ割合
                    （例: 勝ちの局面で、遠回りでも勝ちのままの手なら OK）
1手で勝てる局面（ライオンを取れる・トライできる）は、どのAIでも間違えないので除く。

    uv run python tools/eval_agreement.py --positions 2000 --csv results/agreement.csv
"""

from __future__ import annotations

import argparse
import csv
import random
import time
from pathlib import Path

from dobutsu import Game, Position
from dobutsu.agents import create_agent
from dobutsu.perfect import get_table, ranked_moves

AGENTS = [
    ("random", {}),
    ("greedy", {}),
    ("minimax", {"depth": 3}),
    ("alphabeta", {"depth": 4}),
    ("alphabeta", {"depth": 6}),
    ("alphabeta", {"depth": 8}),
    ("teacher", {"accuracy": 0.7, "depth": 3}),
    ("perfect", {}),
]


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


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--positions", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--csv", type=Path)
    args = ap.parse_args()

    table = get_table()
    # 局面ごとに、合法手の順位（Python の Perfect と同じ順位付け）を先に求めておく
    truth = []
    kept = []
    while len(kept) < args.positions:
        for p in sample_positions(args.positions, args.seed + len(kept) + len(truth) * 7919):
            if len(kept) >= args.positions:
                break
            ranked = ranked_moves(table, Game(p))
            top = ranked[0][1]
            if top == (3, -1):  # 1手で勝てる
                continue
            kept.append(p)
            truth.append((
                {str(mv.move) for mv, r in ranked if r == top},       # 最善手
                {str(mv.move) for mv, r in ranked if r[0] == top[0]}, # 結果が同じ手
                top[0] >= 2,                                           # 勝ちか決着しない局面か
            ))
    positions = kept

    rows = []
    for kind, params in AGENTS:
        agent = create_agent(kind, **params, seed=args.seed) if kind in ("random", "greedy", "teacher") \
            else create_agent(kind, **params)
        best = keep = keep_n = 0
        t0 = time.perf_counter()
        for p, (best_set, same_set, winnable) in zip(positions, truth):
            m = str(agent.select_move(Game(p)))
            best += m in best_set
            if winnable:
                keep_n += 1
                keep += m in same_set
        sec = (time.perf_counter() - t0) / len(positions)
        name = kind + "".join(f" {k}={v}" for k, v in params.items())
        rows.append({"agent": name, "best_move_rate": best / len(positions), "keep_result_rate": keep / keep_n,
                     "ms_per_move": sec * 1000})
        print(f"{name:24s} 最善手 {best / len(positions):6.1%}  勝敗を保つ {keep / keep_n:6.1%}  {sec * 1000:8.2f} ms/手")

    print(f"局面数 {len(positions)}（うち勝ちか決着しない局面 {keep_n}）")
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main()
