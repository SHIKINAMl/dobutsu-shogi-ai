"""完全解析の表から、ネットの学習データ（局面と「正解」）を作る（動物将棋）。

    uv run python -m dobutsu.rl.perfect_data --uniform 2000000 --play 2000000 \
        --out data/perfect_data/dobutsu_v1.npz

局面は2通りの方法で集める。
  uniform  表にある全局面（約2億5千万）から均一に取る。ふだんの対局には出てこない局面も入る
  play     初期局面から対局を進めて出てきた局面。最善手と、それなりの手を混ぜて指す
           （対局ごとに最善手を指す割合を 30〜95% で変える）。同じ局面は1つにまとめ、出てきた回数を数える

1手で勝てる局面（ライオンを取れる・トライできる）は表の57%を占めるが、ネットにとっては易しいので、
--win1-keep の割合（初期値 0.2）だけ残す。
決着した局面は入れない。

評価に使う局面集（rl/evaluate.py の2,000局面と tools/eval_agreement.py の2,000局面）と同じ局面には
heldout の印を付ける。学習で除けば、評価は「見たことのない局面」での成績になる。

保存するもの（局面ごと。N は局面数、A は行動の数 180）:
    key        (N,) uint64      局面の key()（Position.from_key で戻せる）
    obs        (N, planes, rows, cols) uint8   入力。obs * obs_scale[:, None, None] で encode() と同じ値
    obs_scale  (planes,) float32
    legal      (N, ceil(A/8)) uint8   合法手（np.packbits。unpack_mask で戻す）
    best       (N, ceil(A/8)) uint8   最善手（勝ちは最短、負けは最長で粘る手。複数あればすべて）
    keep       (N, ceil(A/8)) uint8   結果（勝ち・引き分け・負け）を変えない手
    outcome    (N,) int8        手番側から見た結果（勝ち 1・負け -1・引き分け 0）
    distance   (N,) int16       決着までの手数（引き分けは 0）
    source     (N,) int8        0 = uniform、1 = play
    visits     (N,) int32       play で出てきた回数（uniform は 1）
    heldout    (N,) bool        評価の局面集と同じ局面
行動番号はすべて手番側から見た向き（encoding.move_to_action）。
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import numpy as np

from .. import Game, Position
from ..perfect import Outcome, full_table_path, get_table, rank_key, ranked_moves
from .encoding import encode, get_spec, move_to_action

SOURCES = {"uniform": 0, "play": 1}
WIN_IN_1 = (3, -1)


def obs_scale(spec) -> np.ndarray:
    """uint8 で保存した入力を encode() の値に戻す倍率。駒の面は 1、持ち駒の面は 1 / 最大枚数。"""
    s = np.ones(spec.planes, dtype=np.float32)
    s[2 * len(spec.piece_types):] = 1.0 / spec.hand_max
    return s


def unpack_mask(bits: np.ndarray, num_actions: int) -> np.ndarray:
    """packbits した手の印を (N, num_actions) の bool に戻す。"""
    return np.unpackbits(bits, axis=-1, count=num_actions).astype(bool)


def label(table, spec, pos: Position) -> dict | None:
    """局面の「正解」。表にない局面・決着した局面は None。"""
    if pos.is_terminal:
        return None
    v = table.probe(pos)
    if v.outcome == Outcome.NOT_IN_TABLE:
        return None
    mvs = table.move_values(pos)
    ranks = [rank_key(mv) for mv in mvs]
    top = max(ranks)
    actions = [move_to_action(spec, pos, mv.move) for mv in mvs]
    best = [a for a, r in zip(actions, ranks) if r == top]
    keep = [a for a, r in zip(actions, ranks) if r[0] == top[0]]
    outcome = 1 if v.outcome == Outcome.WIN else -1 if v.outcome == Outcome.LOSS else 0
    return {"mvs": mvs, "ranks": ranks, "top": top, "actions": actions, "best": best, "keep": keep,
            "outcome": outcome, "distance": v.distance if outcome else 0}


class Collector:
    """集めた局面を、そのまま numpy の配列に詰めていく（Python のオブジェクトで持つとメモリが足りない）。"""

    def __init__(self, spec, holdout: set[int], capacity: int) -> None:
        self.spec = spec
        self.holdout = holdout
        self.scale = obs_scale(spec)
        self.index: dict[int, int] = {}   # canonical_key → 行
        n, a = capacity, spec.num_actions
        self.a = {
            "key": np.zeros(n, np.uint64),
            "obs": np.zeros((n, *spec.obs_shape), np.uint8),
            "legal": np.zeros((n, a), bool),
            "best": np.zeros((n, a), bool),
            "keep": np.zeros((n, a), bool),
            "outcome": np.zeros(n, np.int8),
            "distance": np.zeros(n, np.int16),
            "source": np.zeros(n, np.int8),
            "visits": np.zeros(n, np.int32),
            "heldout": np.zeros(n, bool),
        }

    def __len__(self) -> int:
        return len(self.index)

    def add(self, pos: Position, lab: dict, source: int) -> bool:
        """加えたら True、同じ局面がもうあれば回数だけ数えて False。"""
        ck = pos.canonical_key()
        i = self.index.get(ck)
        a = self.a
        if i is not None:
            a["visits"][i] += 1
            return False
        i = len(self.index)
        self.index[ck] = i
        a["key"][i] = pos.key()
        a["obs"][i] = np.rint(encode(self.spec, pos) / self.scale[:, None, None])
        a["legal"][i, lab["actions"]] = True
        a["best"][i, lab["best"]] = True
        a["keep"][i, lab["keep"]] = True
        a["outcome"][i] = lab["outcome"]
        a["distance"][i] = lab["distance"]
        a["source"][i] = source
        a["visits"][i] = 1
        a["heldout"][i] = ck in self.holdout
        return True

    def arrays(self) -> dict[str, np.ndarray]:
        n = len(self.index)
        out = {k: v[:n] for k, v in self.a.items()}
        for k in ("legal", "best", "keep"):
            out[k] = np.packbits(out[k], axis=1)
        out["obs_scale"] = self.scale
        return out


def holdout_keys(table) -> set[int]:
    """評価に使う局面集（rl/evaluate.py と tools/eval_agreement.py）の局面の canonical_key。"""
    from .evaluate import build_eval_set, sample_positions

    keys = {p.canonical_key() for p in build_eval_set(2000).positions}
    # tools/eval_agreement.py --positions 2000 --seed 0 と同じ手順で局面を選ぶ
    kept: list[Position] = []
    tried = 0
    while len(kept) < 2000:
        for p in sample_positions(2000, 0 + len(kept) + tried * 7919):
            if len(kept) >= 2000:
                break
            tried += 1
            if ranked_moves(table, Game(p))[0][1] == WIN_IN_1:
                continue
            kept.append(p)
    keys |= {p.canonical_key() for p in kept}
    return keys


def sample_uniform(table, spec, col: Collector, n: int, win1_keep: float, rng: random.Random,
                   table_path: Path, log_every: float) -> dict:
    total = int(np.fromfile(table_path, dtype="<u8", count=2, offset=0)[1])
    keys = np.memmap(table_path, dtype="<u8", mode="r", offset=16, shape=(total,))
    stats = {"drawn": 0, "terminal_or_missing": 0, "win1_dropped": 0}
    target = len(col) + n
    t0 = last = time.time()
    while len(col) < target:
        idx = np.sort(np.array([rng.randrange(total) for _ in range(4096)], dtype=np.int64))
        for k in keys[idx]:
            if len(col) >= target:
                break
            stats["drawn"] += 1
            pos = Position.from_key(int(k))
            if rng.random() < 0.5:
                pos = pos.mirrored()
            lab = label(table, spec, pos)
            if lab is None:
                stats["terminal_or_missing"] += 1
                continue
            if lab["top"] == WIN_IN_1 and rng.random() >= win1_keep:
                stats["win1_dropped"] += 1
                continue
            col.add(pos, lab, SOURCES["uniform"])
        if time.time() - last > log_every:
            last = time.time()
            print(f"  uniform {len(col):,}/{target:,}（{last - t0:.0f}秒）", flush=True)
    return stats


def choose_move(lab: dict, p_best: float, rng: random.Random):
    """最善手を p_best の割合で、それ以外は「すぐには負けない手」から選ぶ（なければどれでも）。"""
    mvs, ranks = lab["mvs"], lab["ranks"]
    if rng.random() < p_best:
        return rng.choice([mv.move for mv, r in zip(mvs, ranks) if r == lab["top"]])
    safe = [mv.move for mv, r in zip(mvs, ranks) if not (r[0] == 1 and r[1] <= 2)]
    return rng.choice(safe or [mv.move for mv in mvs])


def sample_play(table, spec, col: Collector, n: int, win1_keep: float, rng: random.Random,
                max_plies: int, log_every: float) -> dict:
    stats = {"games": 0, "positions": 0, "missing": 0, "win1_dropped": 0, "duplicates": 0}
    target = len(col) + n
    t0 = last = time.time()
    while len(col) < target:
        stats["games"] += 1
        p_best = rng.uniform(0.3, 0.95)
        pos = Position.initial()
        seen: dict[int, int] = {}
        for _ in range(max_plies):
            if pos.is_terminal:
                break
            k = pos.key()
            seen[k] = seen.get(k, 0) + 1
            if seen[k] >= 3:  # 千日手
                break
            lab = label(table, spec, pos)
            if lab is None:
                stats["missing"] += 1
                break
            stats["positions"] += 1
            if lab["top"] == WIN_IN_1 and rng.random() >= win1_keep:
                stats["win1_dropped"] += 1
            else:
                stats["duplicates"] += not col.add(pos, lab, SOURCES["play"])
            if len(col) >= target:
                break
            pos = pos.after(choose_move(lab, p_best, rng))
        if time.time() - last > log_every:
            last = time.time()
            print(f"  play {len(col):,}/{target:,}（{stats['games']:,}局、{last - t0:.0f}秒）", flush=True)
    return stats


def summarize(arr: dict[str, np.ndarray]) -> dict:
    out: dict = {"positions": int(len(arr["key"])), "heldout": int(arr["heldout"].sum())}
    for name, s in SOURCES.items():
        m = arr["source"] == s
        if not m.any():
            continue
        oc = arr["outcome"][m]
        d = arr["distance"][m]
        legal = np.unpackbits(arr["legal"][m], axis=1).sum(1)
        best = np.unpackbits(arr["best"][m], axis=1).sum(1)
        out[name] = {
            "positions": int(m.sum()),
            "win": int((oc == 1).sum()), "loss": int((oc == -1).sum()), "draw": int((oc == 0).sum()),
            "win_in_1": int(((oc == 1) & (d == 1)).sum()),
            "distance_mean": float(d[oc != 0].mean()) if (oc != 0).any() else 0.0,
            "distance_max": int(d.max()),
            "legal_mean": float(legal.mean()),
            "best_mean": float(best.mean()),
            "visits_max": int(arr["visits"][m].max()),
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="完全解析の表から、ネットの学習データを作る（動物将棋）")
    ap.add_argument("--uniform", type=int, default=2_000_000, help="表から均一に取る局面の数")
    ap.add_argument("--play", type=int, default=2_000_000, help="対局から取る局面の数（重複を除いた数）")
    ap.add_argument("--win1-keep", type=float, default=0.2, help="1手で勝てる局面を残す割合")
    ap.add_argument("--max-plies", type=int, default=200)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--table", type=Path, default=None, help="元の表（perfect.bin）。省略時は既定の場所")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    spec = get_spec("dobutsu")
    table_path = args.table or full_table_path()
    t0 = time.time()
    table = get_table(table_path)
    print(f"表を読み込みました: {len(table):,}局面（{time.time() - t0:.0f}秒）", flush=True)
    holdout = holdout_keys(table)
    print(f"評価の局面集: {len(holdout):,}局面（重複なし）", flush=True)

    rng = random.Random(args.seed)
    col = Collector(spec, holdout, args.uniform + args.play)
    stats: dict = {}
    t1 = time.time()
    if args.play:
        stats["play"] = sample_play(table, spec, col, args.play, args.win1_keep, rng, args.max_plies, 30)
    if args.uniform:
        stats["uniform"] = sample_uniform(table, spec, col, args.uniform, args.win1_keep, rng, table_path, 30)
    t2 = time.time()
    arr = col.arrays()
    t3 = time.time()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(args.out, **arr)
    meta = {
        "format": "dobutsu-perfect-data-1",
        "args": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
        "table_positions": len(table),
        "holdout_positions": len(holdout),
        "sampling": stats,
        "summary": summarize(arr),
        "seconds": {"sample": round(t2 - t1, 1), "encode": round(t3 - t2, 1), "total": round(time.time() - t0, 1)},
        "bytes": args.out.stat().st_size,
    }
    args.out.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
