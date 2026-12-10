"""AI同士を対局させて、学習用のデータを作る。

    uv run python -m dobutsu.rl.selfplay --game kyoto --sente alphabeta:depth=3 --gote alphabeta:depth=3 -n 200 \
        --random-opening 4 --out data/selfplay/kyoto_ab3.npz

保存するもの（局面ごと。N は全局面数）:
    obs     (N, planes, rows, cols) float32  手番側から見た入力
    action  (N,) int16                       指した手の行動番号（手番側から見た向き）
    mask    (N, num_actions) bool            合法手
    outcome (N,) int8                        その局面の手番側から見た対局の結果（勝ち 1・負け -1・引き分け 0）
    game_id (N,) int32                       何局目か

探索AIの手を「お手本」にした教師あり学習（方策の事前学習）や、価値ネットワークの初期学習に使える。
序盤を random-opening 手だけランダムに指して、同じ対局ばかりにならないようにする。
"""

from __future__ import annotations

import argparse
import random
import time
from pathlib import Path
from typing import Any

import numpy as np

from .. import Color
from .encoding import encode, get_spec, legal_mask, move_to_action
from .env import GameEnv


def make_agent(game: str, text: str) -> Any:
    """"alphabeta:depth=3" のような文字列から AI を作る。"""
    kind, _, rest = text.partition(":")
    params: dict[str, Any] = {}
    for item in filter(None, rest.split(",")):
        k, _, v = item.partition("=")
        params[k] = float(v) if "." in v else int(v)
    if game == "kyoto":
        from ..kyoto.agents import create_agent
    else:
        from ..agents import create_agent
    return create_agent(kind, **params)


def play_games(game: str, sente: str, gote: str, n: int, random_opening: int = 4, max_plies: int = 300,
               seed: int = 0) -> tuple[dict[str, np.ndarray], dict[str, int]]:
    spec = get_spec(game)
    rng = random.Random(seed)
    agents = {Color.SENTE: make_agent(game, sente), Color.GOTE: make_agent(game, gote)}
    obs, actions, masks, outcomes, game_ids = [], [], [], [], []
    stats = {"sente": 0, "gote": 0, "draw": 0}
    for gi in range(n):
        env = GameEnv(game, max_plies)
        env.reset()
        for a in agents.values():
            a.reset()
        movers: list[Color] = []
        r = None
        while True:
            pos = env.game.position
            if env.game.ply < random_opening:
                move = rng.choice(pos.legal_moves())
            else:
                move = agents[pos.side_to_move].select_move(env.game)
            obs.append(encode(spec, pos))
            masks.append(legal_mask(spec, pos))
            actions.append(move_to_action(spec, pos, move))
            movers.append(pos.side_to_move)
            game_ids.append(gi)
            r = env.step(move_to_action(spec, pos, move))
            if r.done:
                break
        for c in movers:
            outcomes.append(0 if r.winner is None else (1 if c == r.winner else -1))
        stats["draw" if r.winner is None else ("sente" if r.winner == Color.SENTE else "gote")] += 1
    data = {
        "obs": np.stack(obs),
        "action": np.array(actions, dtype=np.int16),
        "mask": np.stack(masks),
        "outcome": np.array(outcomes, dtype=np.int8),
        "game_id": np.array(game_ids, dtype=np.int32),
    }
    return data, stats


def main() -> None:
    ap = argparse.ArgumentParser(description="AI同士の対局から学習用データを作る")
    ap.add_argument("--game", choices=["dobutsu", "kyoto"], default="dobutsu")
    ap.add_argument("--sente", default="alphabeta:depth=3")
    ap.add_argument("--gote", default="alphabeta:depth=3")
    ap.add_argument("-n", type=int, default=100, help="対局数")
    ap.add_argument("--random-opening", type=int, default=4, help="序盤にランダムに指す手数")
    ap.add_argument("--max-plies", type=int, default=300)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    t = time.perf_counter()
    data, stats = play_games(args.game, args.sente, args.gote, args.n, args.random_opening, args.max_plies, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(args.out, **data)
    print(f"{args.n} games, {len(data['action'])} positions, {stats}, {time.perf_counter() - t:.1f}s -> {args.out}")


if __name__ == "__main__":
    main()
