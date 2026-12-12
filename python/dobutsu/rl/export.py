"""学習したネットを、C++ の推論（core/include/rl/net.hpp）で読める重みファイルに書き出す。

    uv run python -m dobutsu.rl.export runs/alphazero/dobutsu_v2/ckpt_0300.pt models/alphazero_dobutsu.bin

ブラウザ版（WebAssembly）とローカル版のサーバーは、PyTorch を使わずにこのファイルでネットを動かす。
BatchNorm は推論では1次式（y = γ(x−μ)/√(σ²+ε) + β）なので、直前の畳み込みの重みとバイアスに吸収してから書き出す。
重みは既定で float16（2バイト）で保存する（約1MB。float32 との差は方策・価値とも小さい。tests/test_az_export.py で確認）。
"""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

import numpy as np
import torch
from torch import nn

from .net import PolicyValueNet, load_checkpoint

MAGIC = b"DAZ1"
GAMES = {"dobutsu": 0, "kyoto": 1}


def _fold(conv: nn.Conv2d, bn: nn.BatchNorm2d) -> tuple[np.ndarray, np.ndarray]:
    """畳み込み（バイアスなし）＋BatchNorm を、バイアスつきの畳み込み1つにする。"""
    w = conv.weight.detach().double()
    scale = bn.weight.detach().double() / torch.sqrt(bn.running_var.detach().double() + bn.eps)
    w = w * scale.view(-1, 1, 1, 1)
    b = bn.bias.detach().double() - bn.running_mean.detach().double() * scale
    if conv.bias is not None:
        b = b + conv.bias.detach().double() * scale
    return w.numpy(), b.numpy()


def _linear(fc: nn.Linear) -> tuple[np.ndarray, np.ndarray]:
    return fc.weight.detach().double().numpy(), fc.bias.detach().double().numpy()


def tensors(net: PolicyValueNet) -> list[np.ndarray]:
    """書き出す順に、重みとバイアスを並べる（net.hpp の形式の説明と同じ順）。"""
    net = net.cpu().eval()
    out: list[np.ndarray] = []
    out += _fold(net.stem[0], net.stem[1])
    for blk in net.body:
        out += _fold(blk.c1, blk.b1)
        out += _fold(blk.c2, blk.b2)
    out += _fold(net.p_conv[0], net.p_conv[1])
    out += _linear(net.p_fc)
    out += _fold(net.v_conv[0], net.v_conv[1])
    out += _linear(net.v_fc[0])
    out += _linear(net.v_fc[2])
    return out


def to_bytes(net: PolicyValueNet, dtype: str = "float16") -> bytes:
    spec, cfg = net.spec, net.cfg
    header = [
        1 if dtype == "float16" else 2,
        GAMES[cfg.game], spec.planes, spec.rows, spec.cols, spec.num_actions,
        cfg.channels, cfg.blocks, cfg.policy_channels, net.v_conv[0].out_channels, cfg.value_hidden,
    ]
    np_dtype = np.dtype("<f2") if dtype == "float16" else np.dtype("<f4")
    body = b"".join(t.astype(np_dtype).tobytes() for t in tensors(net))
    return MAGIC + struct.pack("<11i", *header) + body


def export(checkpoint: str | Path, out: str | Path, dtype: str = "float16") -> int:
    net, _ = load_checkpoint(checkpoint, "cpu")
    data = to_bytes(net, dtype)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    return len(data)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("checkpoint", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--dtype", choices=["float16", "float32"], default="float16")
    args = ap.parse_args()
    size = export(args.checkpoint, args.out, args.dtype)
    print(f"{args.out}: {size:,} bytes")


if __name__ == "__main__":
    main()
