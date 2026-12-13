"""完全解析の「正解」から、方策・価値ネットワークを教師あり学習する（動物将棋）。

    uv run python -m dobutsu.rl.imitate --data data/perfect_data/dobutsu_v1.npz --name imitate_v1

学習データは rl/perfect_data.py で作る。ネットの形と保存形式は AlphaZero型（rl/alphazero.py）と同じなので、
できたネットはそのまま MCTS・対局・書き出し（rl/export.py）に使える。

  方策の目標   最善手（複数あれば等しく分ける）。合法手だけで softmax をとる
  価値の目標   手番側から見た結果（勝ち 1・負け -1・引き分け 0）。
               --value-target discounted なら 結果 × gamma^手数（早く勝つ局面ほど 1 に近い）

評価の局面集と同じ局面（heldout）は、--include-heldout を付けない限り学習に使わない。
学習データの一部（--val-frac）は学習に使わず、成績を測るのに使う。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from .encoding import get_spec, mirror_action_perm
from .net import Evaluator, NetConfig, PolicyValueNet, save_checkpoint
from .perfect_data import unpack_mask

RUNS = Path(__file__).resolve().parents[3] / "runs" / "imitate"


class Data:
    """学習データを GPU に載せておき、添字でまとめて取り出す。"""

    def __init__(self, path: Path, device: torch.device, include_heldout: bool, value_target: str,
                 gamma: float) -> None:
        d = np.load(path)
        spec = get_spec("dobutsu")
        keep_rows = np.ones(len(d["key"]), bool) if include_heldout else ~d["heldout"]
        self.n = int(keep_rows.sum())
        self.heldout_dropped = int((~keep_rows).sum())
        a = spec.num_actions
        self.obs = torch.from_numpy(d["obs"][keep_rows]).to(device)
        self.scale = torch.from_numpy(d["obs_scale"]).to(device)[None, :, None, None]
        self.legal = torch.from_numpy(unpack_mask(d["legal"][keep_rows], a)).to(device)
        self.best = torch.from_numpy(unpack_mask(d["best"][keep_rows], a)).to(device)
        self.keep = torch.from_numpy(unpack_mask(d["keep"][keep_rows], a)).to(device)
        outcome = d["outcome"][keep_rows].astype(np.float32)
        distance = d["distance"][keep_rows].astype(np.float32)
        z = outcome * gamma ** distance if value_target == "discounted" else outcome
        self.outcome = torch.from_numpy(outcome).to(device)
        self.z = torch.from_numpy(z.astype(np.float32)).to(device)
        self.source = torch.from_numpy(d["source"][keep_rows].astype(np.int64)).to(device)

    def batch(self, idx: torch.Tensor):
        x = self.obs[idx].float() * self.scale
        return x, self.legal[idx], self.best[idx], self.keep[idx], self.z[idx], self.outcome[idx]


def losses(net: PolicyValueNet, x, legal, best, z):
    logits, value = net(x)
    logits = logits.float().masked_fill(~legal, -1e9)
    target = best.float() / best.sum(1, keepdim=True)
    loss_p = -(target * F.log_softmax(logits, dim=1)).sum(1).mean()
    loss_v = F.mse_loss(value.float(), z)
    return loss_p, loss_v, logits, value.float()


@torch.no_grad()
def validate(net: PolicyValueNet, data: Data, idx: torch.Tensor, batch: int) -> dict[str, float]:
    """取り分けておいた局面で、方策のいちばん高い手が最善手か・結果を保つ手か、価値の符号が合うか。"""
    net.eval()
    sums = {"val_loss_policy": 0.0, "val_loss_value": 0.0}
    hit_best = hit_keep = n_keep = sign_ok = n_sign = 0
    per_source = {0: [0, 0], 1: [0, 0]}
    for i in range(0, len(idx), batch):
        j = idx[i:i + batch]
        x, legal, best, keep, z, outcome = data.batch(j)
        loss_p, loss_v, logits, value = losses(net, x, legal, best, z)
        sums["val_loss_policy"] += loss_p.item() * len(j)
        sums["val_loss_value"] += loss_v.item() * len(j)
        choice = logits.argmax(1)
        ok_best = best.gather(1, choice[:, None]).squeeze(1)
        ok_keep = keep.gather(1, choice[:, None]).squeeze(1)
        hit_best += int(ok_best.sum())
        winnable = outcome >= 0  # 勝ちか引き分けの局面（負けの局面ではどの手も結果を保つ）
        hit_keep += int((ok_keep & winnable).sum())
        n_keep += int(winnable.sum())
        decided = outcome != 0
        sign_ok += int(((value > 0) == (outcome > 0))[decided].sum())
        n_sign += int(decided.sum())
        src = data.source[j]
        for s in per_source:
            m = src == s
            per_source[s][0] += int(ok_best[m].sum())
            per_source[s][1] += int(m.sum())
    n = len(idx)
    out = {k: v / n for k, v in sums.items()}
    out.update(val_best=hit_best / n, val_keep=hit_keep / max(n_keep, 1), val_value_sign=sign_ok / max(n_sign, 1),
               val_best_uniform=per_source[0][0] / max(per_source[0][1], 1),
               val_best_play=per_source[1][0] / max(per_source[1][1], 1))
    return out


def append_csv(path: Path, row: dict) -> None:
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def main() -> None:
    ap = argparse.ArgumentParser(description="完全解析の正解から、方策・価値ネットワークを教師あり学習する（動物将棋）")
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--batch", type=int, default=1024)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--weight-decay", type=float, default=1e-4)
    ap.add_argument("--val-frac", type=float, default=0.01)
    ap.add_argument("--include-heldout", action="store_true", help="評価の局面集と同じ局面も学習に使う")
    ap.add_argument("--value-target", choices=["outcome", "discounted"], default="outcome")
    ap.add_argument("--gamma", type=float, default=0.98)
    ap.add_argument("--channels", type=int, default=64)
    ap.add_argument("--blocks", type=int, default=6)
    ap.add_argument("--eval-positions", type=int, default=2000, help="評価の局面集（rl/evaluate.py）の局面数")
    ap.add_argument("--mcts-simulations", type=int, default=128)
    ap.add_argument("--mcts-positions", type=int, default=500)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    out = RUNS / args.name
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.json").write_text(json.dumps({k: str(v) if isinstance(v, Path) else v
                                                for k, v in vars(args).items()}, indent=2, ensure_ascii=False),
                                     encoding="utf-8")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    torch.backends.cudnn.benchmark = True
    torch.manual_seed(args.seed)
    gen = torch.Generator(device=device).manual_seed(args.seed)

    t0 = time.perf_counter()
    data = Data(args.data, device, args.include_heldout, args.value_target, args.gamma)
    order = torch.randperm(data.n, device=device, generator=gen)
    n_val = int(data.n * args.val_frac)
    val_idx, train_idx = order[:n_val], order[n_val:]
    print(f"data {data.n:,} positions (heldout dropped {data.heldout_dropped:,}), "
          f"train {len(train_idx):,} / val {n_val:,}  ({time.perf_counter() - t0:.0f}s)", flush=True)

    net = PolicyValueNet(NetConfig(game="dobutsu", channels=args.channels, blocks=args.blocks)).to(device)
    print(f"device {device}, params {sum(p.numel() for p in net.parameters()):,}, out {out}", flush=True)
    opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    steps_per_epoch = len(train_idx) // args.batch
    total = steps_per_epoch * args.epochs
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: 0.5 * (1 + math.cos(math.pi * min(s / total, 1.0))))
    perm = torch.from_numpy(mirror_action_perm(get_spec("dobutsu"))).to(device)

    es = None
    if args.eval_positions:
        from .evaluate import build_eval_set
        es = build_eval_set(args.eval_positions)

    for epoch in range(1, args.epochs + 1):
        net.train()
        t1 = time.perf_counter()
        shuffled = train_idx[torch.randperm(len(train_idx), device=device, generator=gen)]
        tot_p = tot_v = 0.0
        for s in range(steps_per_epoch):
            idx = shuffled[s * args.batch:(s + 1) * args.batch]
            x, legal, best, _, z, _ = data.batch(idx)
            # 半分を左右反転（入力は列を逆に、手は行動番号を入れ替える）
            flip = torch.rand(len(idx), device=device, generator=gen) < 0.5
            x = torch.where(flip[:, None, None, None], x.flip(-1), x)
            legal = torch.where(flip[:, None], legal[:, perm], legal)
            best = torch.where(flip[:, None], best[:, perm], best)
            with torch.autocast(device.type, dtype=torch.bfloat16, enabled=device.type == "cuda"):
                loss_p, loss_v, _, _ = losses(net, x, legal, best, z)
            loss = loss_p + loss_v
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            sched.step()
            tot_p += loss_p.item() if s % 50 == 0 else 0.0
            tot_v += loss_v.item() if s % 50 == 0 else 0.0
        samples = max(1, (steps_per_epoch + 49) // 50)
        row: dict = {"epoch": epoch, "lr": opt.param_groups[0]["lr"], "loss_policy": tot_p / samples,
                     "loss_value": tot_v / samples, "train_sec": round(time.perf_counter() - t1, 1)}
        t2 = time.perf_counter()
        row.update(validate(net, data, val_idx, 8192))
        if es is not None:
            from .evaluate import evaluate_mcts, evaluate_policy
            ev = Evaluator(net, cuda_graph=False)
            row.update(evaluate_policy(es, ev))
            if args.mcts_simulations and (epoch % 5 == 0 or epoch == args.epochs):
                row.update(evaluate_mcts(es, ev, args.mcts_simulations, limit=args.mcts_positions))
        row["eval_sec"] = round(time.perf_counter() - t2, 1)
        save_checkpoint(out / "latest.pt", net, iteration=epoch, source="imitate")
        save_checkpoint(out / f"ckpt_{epoch:04d}.pt", net, iteration=epoch, source="imitate")
        print("  ".join(f"{k}={v:.4f}" if isinstance(v, float) else f"{k}={v}" for k, v in row.items()), flush=True)
        append_csv(out / "metrics.csv", row)


if __name__ == "__main__":
    main()
