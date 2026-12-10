"""探索の工夫ごとに、読んだ局面数がどれだけ減るかを比べる。

同じ局面集・同じ深さで、次の4つを比べる（どれも静止探索なし、評価関数は同じ）:
  1. Minimax            枝刈りなし
  2. AlphaBeta          αβ枝刈りだけ
  3. + 手の並べ替え
  4. + 置換表

    uv run python tools/bench_search.py --depth 6 --positions 30 --csv results/bench_search.csv
"""

from __future__ import annotations

import argparse
import csv
import random
import statistics
import time
from pathlib import Path

from dobutsu import Position, Searcher, SearchOptions

VARIANTS = {
    "minimax": dict(alphabeta=False),
    "alphabeta": dict(use_tt=False, use_ordering=False),
    "+ordering": dict(use_tt=False, use_ordering=True),
    "+ordering+tt": dict(use_tt=True, use_ordering=True),
}


def sample_positions(n: int, seed: int) -> list[Position]:
    rng = random.Random(seed)
    out: list[Position] = []
    while len(out) < n:
        p = Position.initial()
        for _ in range(rng.randint(2, 14)):
            moves = p.legal_moves()
            if not moves:
                break
            p = p.after(rng.choice(moves))
        if not p.is_terminal:
            out.append(p)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--depth", type=int, default=6)
    ap.add_argument("--positions", type=int, default=30)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--minimax-max-depth", type=int, default=7, help="Minimax はこの深さまでにする（遅いため）")
    ap.add_argument("--csv", type=Path)
    args = ap.parse_args()

    positions = sample_positions(args.positions, args.seed)
    searcher = Searcher(20)
    rows = []
    print(f"{args.positions} positions, average nodes per search")
    header = f"{'depth':>5} | " + " | ".join(f"{name:>14}" for name in VARIANTS)
    print(header)
    print("-" * len(header))
    for depth in range(1, args.depth + 1):
        cells = []
        for name, opts in VARIANTS.items():
            if name == "minimax" and depth > args.minimax_max_depth:
                cells.append(f"{'-':>14}")
                continue
            nodes, secs, scores = [], [], []
            for p in positions:
                searcher.clear()
                t = time.perf_counter()
                r = searcher.search(p, [], SearchOptions(max_depth=depth, use_quiescence=False, **opts))
                secs.append(time.perf_counter() - t)
                nodes.append(r.nodes)
                scores.append(r.score)
            mean = statistics.mean(nodes)
            rows.append({"depth": depth, "variant": name, "mean_nodes": mean, "mean_seconds": statistics.mean(secs)})
            cells.append(f"{mean:>14,.0f}")
        print(f"{depth:>5} | " + " | ".join(cells))

    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"saved {args.csv}")


if __name__ == "__main__":
    main()
