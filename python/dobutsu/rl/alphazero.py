"""AlphaZero型の学習：自己対戦 → 学習 → 評価 をくり返す。

    uv run python -m dobutsu.rl.alphazero --name dobutsu_v1 --iterations 100
    uv run python -m dobutsu.rl.alphazero --name dobutsu_v1 --resume          # 続きから

1回の反復（iteration）でやること
  1. 自己対戦：今のネット＋MCTS（C++）で games 局指す（parallel 局を同時に進め、葉の評価をまとめて GPU へ）
     - 序盤 temp_plies 手は訪問回数に比例した確率で選び、それ以降は最多訪問の手
     - root の事前確率にディリクレノイズを混ぜて、いろいろな手を試す
     - 指した後の局面の部分木を、次の手の探索に使い回す
  2. 局面・訪問回数の割合（方策の目標）・最終的な勝敗（価値の目標）をリプレイバッファへ
  3. バッファから取り出して学習（半分は盤を左右反転して、データを増やす）
  4. 完全解析との一致率を測り（動物将棋のみ）、ときどき探索AIと対局して、metrics.csv に1行足す。ネットを保存する

結果は <out>/<name>/ に保存する：config.json、metrics.csv、latest.pt、ckpt_XXXX.pt
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import time
from dataclasses import asdict, dataclass, field, fields
from dataclasses import replace as dataclass_replace
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from .. import Color, Game, Status
from .encoding import action_to_move, get_spec, mirror_action_perm
from .mcts import BatchMCTS, MCTSConfig
from .net import Evaluator, NetConfig, PolicyValueNet, load_checkpoint, save_checkpoint

REPO = Path(__file__).resolve().parents[3]


@dataclass
class TrainConfig:
    game: str = "dobutsu"
    iterations: int = 100
    games: int = 512              # 1反復の自己対戦の局数（終わった局の数）
    parallel: int = 512           # 同時に進める局数。1回にネットへ送る局面の数になる
    mcts_threads: int = 1         # C++ の MCTS が木の操作に使うスレッド数
    simulations: int = 128        # 1手あたりの MCTS の訪問回数
    temp_plies: int = 10          # この手数までは確率的に手を選ぶ
    max_plies: int = 200          # 達したら引き分け
    buffer_size: int = 300_000
    batch: int = 512
    train_ratio: float = 4.0      # 1つの局面を平均何回学習に使うか（学習の手数を決める）
    min_buffer: int = 10_000      # バッファがこれだけたまるまでは学習しない
    lr: float = 1e-3
    weight_decay: float = 1e-4
    eval_positions: int = 2000    # 完全解析と比べる局面の数（0 で評価しない）
    mcts_eval_every: int = 5      # MCTS で読んだ手の一致率を測る間隔（反復）
    mcts_eval_positions: int = 500
    match_every: int = 10         # 探索AIと対局する間隔（0 でしない）
    match_games: int = 20
    match_opponent: str = "alphabeta:depth=4"
    ckpt_every: int = 10
    seed: int = 0
    init_from: str = ""           # 最初の重みにするネット（例: 完全解析から教師あり学習したネット）。空なら乱数から
    mix_data: str = ""            # 自己対戦の学習に混ぜる「正解」の学習データ（rl/perfect_data.py で作ったもの）。空なら混ぜない
    mix_weight: float = 1.0       # 混ぜる学習の損失の重み
    net: NetConfig = field(default_factory=NetConfig)
    mcts: MCTSConfig = field(default_factory=MCTSConfig)


# ---------------------------------------------------------------- リプレイバッファ

class ReplayBuffer:
    def __init__(self, cap: int, obs_shape: tuple[int, ...], num_actions: int) -> None:
        self.obs = np.zeros((cap, *obs_shape), dtype=np.float16)  # 値は 0・0.5・1 なので float16 で正確
        self.pi = np.zeros((cap, num_actions), dtype=np.float32)
        self.z = np.zeros(cap, dtype=np.float32)
        self.cap, self.size, self.pos = cap, 0, 0

    def add(self, obs: np.ndarray, pi: np.ndarray, z: np.ndarray) -> None:
        n = min(len(z), self.cap)
        obs, pi, z = obs[-n:], pi[-n:], z[-n:]
        idx = (self.pos + np.arange(n)) % self.cap
        self.obs[idx], self.pi[idx], self.z[idx] = obs, pi, z
        self.pos = (self.pos + n) % self.cap
        self.size = min(self.size + n, self.cap)

    def sample(self, n: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        idx = rng.integers(0, self.size, n)
        return self.obs[idx].astype(np.float32), self.pi[idx], self.z[idx]


# ---------------------------------------------------------------- 自己対戦

@dataclass
class _Slot:
    game: Game
    obs: list[np.ndarray] = field(default_factory=list)
    pi: list[np.ndarray] = field(default_factory=list)
    side: list[Color] = field(default_factory=list)


class SelfPlayer:
    """parallel 局を同時に指し続ける自己対戦係。反復をまたいで対局を続ける。

    木（対局）ごとに、読み終わったらすぐ1手指して次の探索に入る（全部の対局がそろうのを待たない）。
    反復の終わりに残った対局は、次の反復に持ち越す（長引いた数局だけを指し続ける「しっぽ」の時間をなくす）。
    ネットは学習で同じメモリの上で書き換わるので、持ち越した対局の続きは新しいネットで指す。
    """

    def __init__(self, net: PolicyValueNet, cfg: TrainConfig, rng: np.random.Generator) -> None:
        self.cfg = cfg
        self.spec = get_spec(cfg.game)
        self.evaluator = Evaluator(net)
        self.n_trees = cfg.parallel
        self.mcts = BatchMCTS(self.spec, self.evaluator, self.n_trees, cfg.mcts, seed=int(rng.integers(2**62)),
                              threads=cfg.mcts_threads)
        self.slots: dict[int, _Slot] = {}

    def _new_game(self, tree: int) -> None:
        g = self.spec.game_cls(self.spec.position_cls.initial(), self.cfg.mcts.repetition_limit)
        self.mcts.set_root(tree, g.position, g.keys)
        self.slots[tree] = _Slot(g)

    def run(self, games: int, drain: bool = False) -> tuple[dict, dict]:
        """games 局が終わるまで指し、その局の局面を返す。

        drain=False なら、終わった対局の代わりにすぐ新しい対局を始め、残った対局は次に持ち越す。
        drain=True なら games 局だけ始めて、全部終わるまで指す（テスト・小さな実験用）。
        """
        cfg, spec, mcts = self.cfg, self.spec, self.mcts
        started = 0
        fresh = []
        for t in range(self.n_trees):
            if t not in self.slots and (not drain or started < games):
                self._new_game(t)
                started += 1
                fresh.append(t)
        if fresh:
            mcts.begin(fresh, cfg.simulations, add_noise=True)
        evals0, calls0 = mcts.evals, mcts.eval_calls
        obs_all, pi_all, z_all = [], [], []
        stats = {"sente": 0, "gote": 0, "draw": 0, "plies": 0, "repetition": 0}
        finished = 0
        while finished < games:
            fin = mcts.step()
            if not fin:
                if not mcts.has_active:
                    raise RuntimeError("self-play stalled")
                continue
            obs = mcts.root_obs(fin)
            pis = mcts.policies(fin)
            actions = mcts.choose(fin, [1.0 if self.slots[t].game.ply < cfg.temp_plies else 0.0 for t in fin])
            restart: list[int] = []
            for k, (t, a) in enumerate(zip(fin, actions)):
                s = self.slots[t]
                s.obs.append(obs[k])
                s.pi.append(pis[k])
                pos = s.game.position
                s.side.append(pos.side_to_move)
                s.game.play(action_to_move(spec, pos, a))
                if not (s.game.is_over or s.game.ply >= cfg.max_plies):
                    mcts.advance(t, a)
                    restart.append(t)
                    continue
                # 終局：局面に勝敗（その局面の手番側から見て）を付けて渡す
                r = s.game.result
                winner = None if r == Status.ONGOING else (Color.SENTE if r == Status.SENTE_WIN else Color.GOTE)
                obs_all.extend(s.obs)
                pi_all.extend(s.pi)
                z_all.extend(0.0 if winner is None else (1.0 if c == winner else -1.0) for c in s.side)
                stats["draw" if winner is None else ("sente" if winner == Color.SENTE else "gote")] += 1
                stats["plies"] += s.game.ply
                stats["repetition"] += int(s.game.is_over and s.game.end_reason.name == "REPETITION")
                finished += 1
                del self.slots[t]
                if not drain or started < games:
                    self._new_game(t)  # 終わった木の番号で次の対局を始める
                    started += 1
                    restart.append(t)
            if restart:
                mcts.begin(restart, cfg.simulations, add_noise=True)
        stats["evals"], stats["eval_calls"] = mcts.evals - evals0, mcts.eval_calls - calls0
        data = {"obs": np.stack(obs_all), "pi": np.stack(pi_all), "z": np.array(z_all, dtype=np.float32)}
        return data, stats


def self_play(net: PolicyValueNet, cfg: TrainConfig, rng: np.random.Generator) -> tuple[dict, dict]:
    """cfg.games 局だけ指して終える（同時に進めるのは min(parallel, games) 局）。"""
    small = dataclass_replace(cfg, parallel=min(cfg.parallel, cfg.games))
    return SelfPlayer(net, small, rng).run(cfg.games, drain=True)


# ---------------------------------------------------------------- 学習

def train_steps(net: PolicyValueNet, opt: torch.optim.Optimizer, buf: ReplayBuffer, steps: int, batch: int,
                perm: torch.Tensor, rng: np.random.Generator, device: torch.device,
                mix=None, mix_weight: float = 1.0) -> dict[str, float]:
    """mix（imitate.Data）があれば、毎回同じ数の「正解」の局面も一緒に学ぶ（お手本を忘れないようにする）。"""
    net.train()
    tot_p = tot_v = tot_mp = tot_mv = 0.0
    for _ in range(steps):
        obs, pi, z = buf.sample(batch, rng)
        x = torch.from_numpy(obs).to(device)
        p = torch.from_numpy(pi).to(device)
        v = torch.from_numpy(z).to(device)
        # 半分を左右反転（入力は列を逆に、方策は行動番号を入れ替え。反転は2回で元に戻るので perm は自分自身の逆）
        flip = torch.from_numpy(rng.random(batch) < 0.5).to(device)
        x = torch.where(flip[:, None, None, None], x.flip(-1), x)
        p = torch.where(flip[:, None], p[:, perm], p)
        logits, value = net(x)
        loss_p = -(p * F.log_softmax(logits, dim=1)).sum(1).mean()
        loss_v = F.mse_loss(value, v)
        loss = loss_p + loss_v
        if mix is not None:
            from .imitate import losses as imitate_losses
            idx = torch.randint(mix.n, (batch,), device=device)
            mx, legal, best, _, mz, _ = mix.batch(idx)
            mflip = torch.rand(batch, device=device) < 0.5
            mx = torch.where(mflip[:, None, None, None], mx.flip(-1), mx)
            legal = torch.where(mflip[:, None], legal[:, perm], legal)
            best = torch.where(mflip[:, None], best[:, perm], best)
            mp, mv, _, _ = imitate_losses(net, mx, legal, best, mz)
            loss = loss + mix_weight * (mp + mv)
            tot_mp += mp.item()
            tot_mv += mv.item()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
        tot_p += loss_p.item()
        tot_v += loss_v.item()
    out = {"loss_policy": tot_p / max(steps, 1), "loss_value": tot_v / max(steps, 1)}
    if mix is not None:
        out.update(loss_mix_policy=tot_mp / max(steps, 1), loss_mix_value=tot_mv / max(steps, 1))
    return out


# ---------------------------------------------------------------- 本体

def _config_from_dict(d: dict) -> TrainConfig:
    """config.json から設定を戻す。古い版にしかない項目（workers など）は捨てる。"""
    d = dict(d)
    net = NetConfig(**d.pop("net"))
    mc = MCTSConfig(**d.pop("mcts"))
    known = {f.name for f in fields(TrainConfig)}
    return TrainConfig(**{k: v for k, v in d.items() if k in known}, net=net, mcts=mc)


def run(cfg: TrainConfig, out: Path, resume: bool) -> None:
    out.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    torch.backends.cudnn.benchmark = True
    torch.manual_seed(cfg.seed)
    rng = np.random.default_rng(cfg.seed)

    start_iter = 1
    if resume and (out / "latest.pt").exists():
        iterations = cfg.iterations  # 反復回数だけはコマンドラインの値で延ばせるようにする
        cfg = _config_from_dict(json.loads((out / "config.json").read_text(encoding="utf-8")))
        cfg.iterations = iterations
        net, ckpt = load_checkpoint(out / "latest.pt", device)
        opt = torch.optim.AdamW(net.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
        opt.load_state_dict(ckpt["optimizer"])
        start_iter = ckpt["iteration"] + 1
        rng = np.random.default_rng(cfg.seed + start_iter)
        print(f"resume from iteration {ckpt['iteration']}")
    else:
        cfg.net.game = cfg.game
        if cfg.init_from:
            # 教師あり学習などで作ったネットから始める（ネットの形もそのネットに合わせる）
            net, _ = load_checkpoint(cfg.init_from, device)
            cfg.net = net.cfg
            if cfg.net.game != cfg.game:
                raise ValueError(f"init_from のネットは {cfg.net.game} 用です（--game {cfg.game}）")
            print(f"init from {cfg.init_from}")
        else:
            net = PolicyValueNet(cfg.net).to(device)
        opt = torch.optim.AdamW(net.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay)
        (out / "config.json").write_text(json.dumps(asdict(cfg), indent=2, ensure_ascii=False), encoding="utf-8")
    spec = get_spec(cfg.game)  # 続きからのときは保存した設定のゲーム（コマンドラインの --game ではない）
    n_params = sum(p.numel() for p in net.parameters())
    print(f"device {device} ({torch.cuda.get_device_name(0) if device.type == 'cuda' else 'cpu'}), "
          f"params {n_params:,}, out {out}")

    buf = ReplayBuffer(cfg.buffer_size, spec.obs_shape, spec.num_actions)
    mix = None
    if cfg.mix_data:
        from .imitate import Data
        mix = Data(Path(cfg.mix_data), device, include_heldout=False, value_target="outcome", gamma=1.0)
        print(f"mix data: {mix.n:,} positions from {cfg.mix_data} (weight {cfg.mix_weight})")
    perm = torch.from_numpy(mirror_action_perm(spec)).to(device)

    es = None
    if cfg.game == "dobutsu" and cfg.eval_positions > 0:
        from .evaluate import build_eval_set
        t = time.perf_counter()
        es = build_eval_set(cfg.eval_positions)
        print(f"eval set: {len(es.positions)} positions ({time.perf_counter() - t:.1f}s)")

    player = SelfPlayer(net, cfg, rng)
    metrics_path = out / "metrics.csv"
    for it in range(start_iter, cfg.iterations + 1):
        row: dict[str, float | int | str] = {"iteration": it}
        t0 = time.perf_counter()
        data, st = player.run(cfg.games)
        t_sp = time.perf_counter() - t0
        buf.add(data["obs"], data["pi"], data["z"])
        n_new = len(data["z"])
        row.update(positions=n_new, buffer=buf.size, avg_plies=st["plies"] / cfg.games,
                   sente_win=st["sente"], gote_win=st["gote"], draw=st["draw"], repetition=st["repetition"],
                   selfplay_sec=round(t_sp, 1), positions_per_sec=round(n_new / t_sp, 1),
                   nn_batch=round(st["evals"] / max(st["eval_calls"], 1), 1))

        t1 = time.perf_counter()
        if buf.size >= cfg.min_buffer:
            steps = max(1, math.ceil(n_new * cfg.train_ratio / cfg.batch))
            row.update(train_steps=steps, **train_steps(net, opt, buf, steps, cfg.batch, perm, rng, device,
                                                           mix, cfg.mix_weight))
        row["train_sec"] = round(time.perf_counter() - t1, 1)

        t2 = time.perf_counter()
        if es is not None:
            from .evaluate import evaluate_mcts, evaluate_policy
            ev = player.evaluator  # 録画済みの CUDA Graph を使い回す
            row.update(evaluate_policy(es, ev))
            if cfg.mcts_eval_every and it % cfg.mcts_eval_every == 0:
                row.update(evaluate_mcts(es, ev, cfg.simulations, cfg.mcts, limit=cfg.mcts_eval_positions))
        save_checkpoint(out / "latest.pt", net, optimizer=opt.state_dict(), iteration=it)
        if cfg.ckpt_every and it % cfg.ckpt_every == 0:
            save_checkpoint(out / f"ckpt_{it:04d}.pt", net, iteration=it)
        if cfg.match_every and it % cfg.match_every == 0:
            from .agent import AlphaZeroAgent
            from .match import make_agent, play_match
            m = play_match(cfg.game, lambda: AlphaZeroAgent(out / "latest.pt", cfg.simulations),
                           make_agent(cfg.game, cfg.match_opponent), cfg.match_games, seed=it,
                           max_plies=cfg.max_plies)
            row.update(match_score=round(m.a_score, 3), match=str(m))
        row["eval_sec"] = round(time.perf_counter() - t2, 1)

        print("  ".join(f"{k}={v:.4f}" if isinstance(v, float) else f"{k}={v}" for k, v in row.items()), flush=True)
        _append_csv(metrics_path, row)


def _append_csv(path: Path, row: dict) -> None:
    rows: list[dict] = []
    if path.exists():
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    rows.append({k: str(v) for k, v in row.items()})
    keys: list[str] = []
    for r in rows:
        keys.extend(k for k in r if k not in keys)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description="AlphaZero型の学習（自己対戦→学習→評価）")
    ap.add_argument("--name", default="dobutsu")
    ap.add_argument("--out", type=Path, default=REPO / "runs" / "alphazero")
    ap.add_argument("--resume", action="store_true", help="<out>/<name>/latest.pt から続ける")
    d = TrainConfig()
    for f in ("game", "iterations", "games", "parallel", "mcts_threads", "simulations", "temp_plies", "max_plies", "buffer_size",
              "batch", "train_ratio", "min_buffer", "lr", "weight_decay", "eval_positions", "mcts_eval_every",
              "mcts_eval_positions", "match_every", "match_games", "match_opponent", "ckpt_every", "seed", "init_from", "mix_data", "mix_weight"):
        ap.add_argument("--" + f.replace("_", "-"), type=type(getattr(d, f)), default=getattr(d, f))
    ap.add_argument("--channels", type=int, default=d.net.channels)
    ap.add_argument("--blocks", type=int, default=d.net.blocks)
    args = ap.parse_args()
    cfg = TrainConfig(**{k: getattr(args, k) for k in asdict(d) if k not in ("net", "mcts")})
    cfg.net = NetConfig(game=args.game, channels=args.channels, blocks=args.blocks)
    run(cfg, args.out / args.name, args.resume)


if __name__ == "__main__":
    main()
