"""AIの強さを、決まった相手・決まった局数で測る（完全解析のない京都将棋のための物差し）。

学習中の記録（10反復ごとに20局）は上下が大きく、工夫が効いたかを判断できない。そこで次の3つを用意する。

1. run：測りたい AI を、決まった相手（既定は AlphaBeta の深さ4・6・8）と決まった序盤で対局させ、
   1局ずつ棋譜を runs/gauntlet/<name>.jsonl に書く。序盤はランダムな2手を seed から決め、
   同じ序盤で先手・後手を入れ替えて2局ずつ指す（どの AI を測っても同じ序盤の組になる）。
   途中で止めても、同じコマンドで残りの対局だけを続けられる。
2. elo：runs/gauntlet/ の対局をまとめて、Elo（強さの点数）を求める。
   AlphaBeta（深さ4）を 0 点に固定し、Bradley-Terry モデルの最尤推定で全員の点数を同時に決める。
   幅（95%）は、対局を選び直して計算し直す（ブートストラップ）ことで求める。
3. losses：測った AI が負けた対局を、AlphaBeta で1手ずつ調べ直し、負けた原因を分ける
   （勝ちを逃した／詰みのある手を指した／その前から形勢が悪かった）。

    uv run python -m dobutsu.rl.gauntlet run --name kyoto_v1_s200 --player alphazero:simulations=200
    uv run python -m dobutsu.rl.gauntlet run --name ab_ladder --player alphabeta:depth=4 --opponents alphabeta:depth=6 alphabeta:depth=8
    uv run python -m dobutsu.rl.gauntlet elo
    uv run python -m dobutsu.rl.gauntlet losses --name kyoto_v1_s200

AI は "種類:引数=値,…" で書く（dobutsu.rl.match.make_agent と同じ）。強化学習AIの model には、
書き出した重み（.bin）か、学習のチェックポイント（.pt。runs/gauntlet/models/ に書き出してから使う）を渡せる。
時間をそろえた対局は、両方に time_limit（秒）を付ける（例：alphazero:simulations=100000,time_limit=1 と
alphabeta:depth=64,time_limit=1）。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import time
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import Color, Status

ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = ROOT / "runs" / "gauntlet"
DEFAULT_OPPONENTS = ["alphabeta:depth=4", "alphabeta:depth=6", "alphabeta:depth=8"]
ANCHOR = "alphabeta:depth=4"
MATE_BOUND = 100000 - 1000  # これ以上の評価値は「勝ちを読み切った」（core/include/kyoto/eval.hpp の kMateBound）


# ---------- 序盤 ----------

def openings(game: str, pairs: int, plies: int = 2, seed: int = 0) -> list[list[str]]:
    """seed から決まる序盤（ランダムな plies 手）を pairs 個。数手で終わってしまう手順は選び直す。"""
    from .encoding import get_spec

    spec = get_spec(game)
    rng = random.Random(seed)
    out = []
    while len(out) < pairs:
        g = spec.game_cls()
        moves = []
        for _ in range(plies):
            if g.is_over:
                break
            m = rng.choice(g.position.legal_moves())
            g.play(m)
            moves.append(str(m))
        if not g.is_over:
            out.append(moves)
    return out


def play_str(g: Any, move: str) -> None:
    for m in g.position.legal_moves():
        if str(m) == move:
            g.play(m)
            return
    raise ValueError(f"指せない手です: {move}")


# ---------- AI ----------

def resolve_spec(game: str, spec: str) -> str:
    """model=*.pt なら重みを書き出して、model=*.bin に置き換える。"""
    kind, _, rest = spec.partition(":")
    items = [x for x in rest.split(",") if x]
    for i, item in enumerate(items):
        k, _, v = item.partition("=")
        if k == "model" and v.endswith(".pt"):
            src = Path(v)
            dst = OUT_DIR / "models" / f"{src.parent.name}_{src.stem}.bin"
            if not dst.is_file() or dst.stat().st_mtime < src.stat().st_mtime:
                from .export import export

                dst.parent.mkdir(parents=True, exist_ok=True)
                export(src, dst)
            items[i] = f"model={dst}"
    return kind + (":" + ",".join(items) if items else "")


_AGENTS: dict[tuple[str, str], Any] = {}


def _agent(game: str, spec: str) -> Any:
    key = (game, spec)
    if key not in _AGENTS:
        from .match import make_agent

        _AGENTS[key] = make_agent(game, spec)()
    return _AGENTS[key]


# ---------- 1局 ----------

@dataclass(frozen=True)
class Task:
    game: str
    player: str  # 表示名（label）
    player_spec: str
    opponent: str
    pair: int
    player_sente: bool
    opening: tuple[str, ...]
    max_plies: int

    @property
    def key(self) -> tuple[str, str, int, bool]:
        return (self.player, self.opponent, self.pair, self.player_sente)


def play_one(t: Task) -> dict[str, Any]:
    from .encoding import get_spec

    a = _agent(t.game, t.player_spec)
    b = _agent(t.game, t.opponent)
    a.reset()
    b.reset()
    g = get_spec(t.game).game_cls()
    for m in t.opening:
        play_str(g, m)
    record = []  # [手, 指した側（"a"/"b"）, 秒, 評価値（手番側から見た）]
    while not g.is_over and g.ply < t.max_plies:
        a_to_move = (g.position.side_to_move == Color.SENTE) == t.player_sente
        ai = a if a_to_move else b
        t0 = time.perf_counter()
        m = ai.select_move(g)
        sec = time.perf_counter() - t0
        info = getattr(ai, "last_info", None)
        record.append([str(m), "a" if a_to_move else "b", round(sec, 4), getattr(info, "score", None)])
        g.play(m)
    if g.result == Status.ONGOING:
        winner, reason = None, "max plies"
    else:
        winner = "a" if (g.result == Status.SENTE_WIN) == t.player_sente else "b"
        reason = str(g.end_reason).split(".")[-1].lower()
    return {
        "game": t.game, "player": t.player, "player_spec": t.player_spec, "opponent": t.opponent,
        "pair": t.pair, "player_sente": t.player_sente, "opening": list(t.opening),
        "winner": winner, "reason": reason, "plies": g.ply, "moves": record,
    }


def read_records(paths: Iterable[Path]) -> list[dict[str, Any]]:
    out = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            out.extend(json.loads(line) for line in f if line.strip())
    return out


def run(args: argparse.Namespace) -> None:
    out = OUT_DIR / f"{args.name}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    spec = resolve_spec(args.game, args.player)
    label = args.label or args.player
    ops = openings(args.game, (args.games + 1) // 2, args.opening_plies, args.seed)
    tasks = [Task(args.game, label, spec, opp, i // 2, i % 2 == 0, tuple(ops[i // 2]), args.max_plies)
             for opp in args.opponents for i in range(args.games)]
    done = {(r["player"], r["opponent"], r["pair"], r["player_sente"]) for r in read_records([out])} if out.exists() else set()
    todo = [t for t in tasks if t.key not in done]
    print(f"{label}：{len(tasks)}局のうち {len(todo)}局を指す（{args.workers}プロセス）→ {out}", flush=True)
    t0 = time.time()
    with open(out, "a", encoding="utf-8") as f, ProcessPoolExecutor(args.workers) as ex:
        futs = [ex.submit(play_one, t) for t in todo]
        for n, fut in enumerate(as_completed(futs), 1):
            f.write(json.dumps(fut.result(), ensure_ascii=False) + "\n")
            f.flush()
            if n % 20 == 0 or n == len(futs):
                print(f"  {n}/{len(futs)}局（{time.time() - t0:.0f}秒）", flush=True)
    print_table(read_records([out]), label)


# ---------- 集計 ----------

def score_table(records: list[dict[str, Any]], player: str) -> list[tuple[str, int, int, int, float, float, float]]:
    """相手ごとの 勝ち・負け・引き分け・得点・測った AI の1手の平均秒・相手の1手の平均秒。"""
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        if r["player"] == player:
            by[r["opponent"]].append(r)
    rows = []
    for opp, rs in by.items():
        w = sum(r["winner"] == "a" for r in rs)
        l = sum(r["winner"] == "b" for r in rs)
        d = len(rs) - w - l

        def avg(side: str) -> float:
            xs = [m[2] for r in rs for m in r["moves"] if m[1] == side]
            return sum(xs) / len(xs) if xs else 0.0

        rows.append((opp, w, l, d, (w + 0.5 * d) / len(rs), avg("a"), avg("b")))
    return rows


def print_table(records: list[dict[str, Any]], player: str) -> None:
    print(f"\n{player}")
    print(f"{'相手':<28}{'勝':>5}{'負':>5}{'分':>4}{'得点':>8}{'1手(自分)':>11}{'1手(相手)':>11}")
    for opp, w, l, d, s, ta, tb in score_table(records, player):
        print(f"{opp:<28}{w:>5}{l:>5}{d:>4}{s:>8.1%}{ta:>10.2f}s{tb:>10.2f}s")


def _games(records: list[dict[str, Any]]) -> list[tuple[str, str, float]]:
    """(甲, 乙, 甲の得点) の列。"""
    out = []
    for r in records:
        s = 1.0 if r["winner"] == "a" else 0.0 if r["winner"] == "b" else 0.5
        out.append((r["player"], r["opponent"], s))
    return out


def fit_elo(games: list[tuple[str, str, float]], anchor: str = ANCHOR, iters: int = 2000) -> dict[str, float]:
    """Bradley-Terry モデルの最尤推定（MM 法）で Elo を求める。anchor を 0 点に固定する。
    全勝・全敗でも有限の値になるように、各 AI に anchor との引き分けを1局ずつ足す（弱い事前分布）。"""
    names = sorted({x for a, b, _ in games for x in (a, b)} | {anchor})
    idx = {n: i for i, n in enumerate(names)}
    k = len(names)
    wins = [0.0] * k
    n = [[0.0] * k for _ in range(k)]
    for a, b, s in games + [(x, anchor, 0.5) for x in names if x != anchor]:
        i, j = idx[a], idx[b]
        n[i][j] += 1
        n[j][i] += 1
        wins[i] += s
        wins[j] += 1 - s
    gamma = [1.0] * k
    for _ in range(iters):
        new = []
        for i in range(k):
            den = sum(n[i][j] / (gamma[i] + gamma[j]) for j in range(k) if n[i][j])
            new.append(max(wins[i], 1e-9) / den if den else gamma[i])
        g0 = new[idx[anchor]]
        new = [g / g0 for g in new]
        if max(abs(math.log(x / y)) for x, y in zip(new, gamma)) < 1e-10:
            gamma = new
            break
        gamma = new
    return {nm: 400 * math.log10(gamma[idx[nm]]) for nm in names}


def connected_to(games: list[tuple[str, str, float]], anchor: str) -> set[str]:
    """anchor から対局をたどって行き着ける AI の集まり。
    つながっていない AI は、anchor との比べようがない（事前分布の引き分けだけで 0 点の近くに出てしまう）。"""
    adj: dict[str, set[str]] = defaultdict(set)
    for a, b, _ in games:
        adj[a].add(b)
        adj[b].add(a)
    seen, stack = {anchor}, [anchor]
    while stack:
        for y in adj[stack.pop()] - seen:
            seen.add(y)
            stack.append(y)
    return seen


def elo(args: argparse.Namespace) -> None:
    paths = [OUT_DIR / f"{n}.jsonl" for n in args.names] if args.names else sorted(OUT_DIR.glob("*.jsonl"))
    records = [r for r in read_records(paths) if r["game"] == args.game]
    games = _games(records)
    reach = connected_to(games, args.anchor)
    apart = sorted({x for a, b, _ in games for x in (a, b)} - reach)
    games = [g for g in games if g[0] in reach]
    est = fit_elo(games, args.anchor)
    rng = random.Random(0)
    boots: dict[str, list[float]] = defaultdict(list)
    for _ in range(args.bootstrap):
        sample = [games[rng.randrange(len(games))] for _ in games]
        for nm, v in fit_elo(sample, args.anchor, 300).items():
            boots[nm].append(v)
    count: dict[str, int] = defaultdict(int)
    for a, b, _ in games:
        count[a] += 1
        count[b] += 1
    print(f"Elo（{args.anchor} = 0。幅は95%、ブートストラップ {args.bootstrap}回）")
    print(f"{'AI':<44}{'Elo':>7}{'95%の幅':>18}{'局数':>7}")
    for nm in sorted(est, key=lambda x: -est[x]):
        bs = sorted(boots[nm])
        lo, hi = (bs[int(0.025 * len(bs))], bs[int(0.975 * len(bs)) - 1]) if bs else (est[nm], est[nm])
        print(f"{nm:<44}{est[nm]:>7.0f}{f'{lo:.0f} 〜 {hi:.0f}':>18}{count[nm]:>7}")
    if apart:
        print(f"{args.anchor} と対局でつながっていないので外した：{', '.join(apart)}")
    if args.json:
        Path(args.json).write_text(json.dumps({"anchor": args.anchor, "elo": est}, ensure_ascii=False, indent=1),
                                   encoding="utf-8")


# ---------- 負けた対局を調べる ----------

def _search_score(game: str, spec: str, g: Any) -> int:
    ai = _agent(game, spec)
    ai.reset()
    ai.select_move(g)
    return int(ai.last_info.score)


def analyze_game(r: dict[str, Any], judge: str, bad: int) -> dict[str, Any]:
    """測った AI（"a"）の手ごとに、指す前と指した後の局面を judge（探索AI）で評価し直す。
    評価値はすべて測った AI から見た値。"""
    from .encoding import get_spec

    g = get_spec(r["game"]).game_cls()
    for m in r["opening"]:
        play_str(g, m)
    rows = []
    for move, side, _, _ in r["moves"]:
        if side == "a" and not g.is_over:
            before = _search_score(r["game"], judge, g)
            play_str(g, move)
            after = None if g.is_over else -_search_score(r["game"], judge, g)
            rows.append({"ply": g.ply, "move": move, "before": before, "after": after})
        else:
            play_str(g, move)
    missed = next((x for x in rows if x["before"] >= MATE_BOUND and (x["after"] is None or x["after"] < MATE_BOUND)), None)
    blunder = next((x for x in rows if x["before"] > -MATE_BOUND and x["after"] is not None and x["after"] <= -MATE_BOUND), None)
    first_bad = next((x for x in rows if x["before"] <= -bad), None)
    if missed:
        kind = "勝ちを逃した"
    elif blunder and (first_bad is None or first_bad["ply"] >= blunder["ply"]):
        kind = "互角以上から詰みのある手を指した"
    elif blunder:
        kind = "形勢を損ねてから詰みのある手を指した"
    else:
        kind = "読める範囲では避けられなかった"
    return {"pair": r["pair"], "player_sente": r["player_sente"], "opponent": r["opponent"], "plies": r["plies"],
            "kind": kind, "missed_win": missed, "mate_blunder": blunder, "first_bad": first_bad, "rows": rows}


def losses(args: argparse.Namespace) -> None:
    records = [r for r in read_records([OUT_DIR / f"{args.name}.jsonl"]) if r["winner"] == "b"]
    if args.opponent:
        records = [r for r in records if r["opponent"] == args.opponent]
    print(f"負けた対局 {len(records)}局を {args.judge} で調べる", flush=True)
    with ProcessPoolExecutor(args.workers) as ex:
        res = list(ex.map(analyze_game, records, [args.judge] * len(records), [args.bad] * len(records)))
    out = OUT_DIR / f"{args.name}.losses.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    kinds: dict[str, int] = defaultdict(int)
    for x in res:
        kinds[x["kind"]] += 1
    print(f"\n負けた原因（{args.judge} で判定。「形勢を損ねた」は評価値 -{args.bad} 以下）")
    for k, v in sorted(kinds.items(), key=lambda kv: -kv[1]):
        print(f"  {k}：{v}局（{v / len(res):.0%}）")
    bl = [x["mate_blunder"] for x in res if x["mate_blunder"]]
    if bl:
        dist = sorted(100000 - abs(x["after"]) for x in bl)
        plies = sorted(x["ply"] for x in bl)
        print(f"  詰みのある手を指したあと、負けまでの手数（中央値）：{dist[len(dist) // 2]}手")
        print(f"  詰みのある手を指した手数（中央値）：{plies[len(plies) // 2]}手目")
    print(f"→ {out}")


# ---------- CLI ----------

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("run", help="決まった相手と対局させる")
    p.add_argument("--name", required=True, help="結果のファイル名（runs/gauntlet/<name>.jsonl）")
    p.add_argument("--player", required=True, help='測る AI（例 "alphazero:simulations=200"）')
    p.add_argument("--label", help="表示名（既定は --player と同じ）")
    p.add_argument("--opponents", nargs="+", default=DEFAULT_OPPONENTS)
    p.add_argument("--games", type=int, default=100, help="相手ごとの局数（偶数）")
    p.add_argument("--game", default="kyoto")
    p.add_argument("--opening-plies", type=int, default=2)
    p.add_argument("--seed", type=int, default=12345)
    p.add_argument("--max-plies", type=int, default=300)
    p.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    p.set_defaults(func=run)

    p = sub.add_parser("elo", help="Elo を求める")
    p.add_argument("names", nargs="*", help="使う結果（既定は runs/gauntlet/ のすべて）")
    p.add_argument("--game", default="kyoto")
    p.add_argument("--anchor", default=ANCHOR)
    p.add_argument("--bootstrap", type=int, default=200)
    p.add_argument("--json", help="点数を JSON に書く")
    p.set_defaults(func=elo)

    p = sub.add_parser("losses", help="負けた対局の原因を調べる")
    p.add_argument("--name", required=True)
    p.add_argument("--opponent", help="この相手との対局だけ調べる")
    p.add_argument("--judge", default="alphabeta:depth=8", help="判定に使う探索AI")
    p.add_argument("--bad", type=int, default=300, help="これ以下の評価値を「形勢が悪い」とする")
    p.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    p.set_defaults(func=losses)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
