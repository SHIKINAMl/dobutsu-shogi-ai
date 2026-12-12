"""AlphaZero型の方策・価値ネットワーク（小さな ResNet）。

入力: (planes, rows, cols)（encoding.encode の形、手番側から見た向き）
出力: 方策のロジット (num_actions,) と、局面の価値（手番側から見て -1〜1）
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import torch
import torch.nn.functional as F
from torch import nn

from .encoding import GameSpec, get_spec


@dataclass
class NetConfig:
    game: str = "dobutsu"
    channels: int = 64
    blocks: int = 6
    policy_channels: int = 32
    value_hidden: int = 64

    def to_dict(self) -> dict:
        return asdict(self)


class ResBlock(nn.Module):
    def __init__(self, ch: int) -> None:
        super().__init__()
        self.c1 = nn.Conv2d(ch, ch, 3, padding=1, bias=False)
        self.b1 = nn.BatchNorm2d(ch)
        self.c2 = nn.Conv2d(ch, ch, 3, padding=1, bias=False)
        self.b2 = nn.BatchNorm2d(ch)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = F.relu(self.b1(self.c1(x)))
        y = self.b2(self.c2(y))
        return F.relu(x + y)


class PolicyValueNet(nn.Module):
    def __init__(self, cfg: NetConfig) -> None:
        super().__init__()
        self.cfg = cfg
        spec: GameSpec = get_spec(cfg.game)
        self.spec = spec
        ch = cfg.channels
        cells = spec.rows * spec.cols
        self.stem = nn.Sequential(nn.Conv2d(spec.planes, ch, 3, padding=1, bias=False), nn.BatchNorm2d(ch), nn.ReLU())
        self.body = nn.Sequential(*[ResBlock(ch) for _ in range(cfg.blocks)])
        self.p_conv = nn.Sequential(nn.Conv2d(ch, cfg.policy_channels, 1, bias=False),
                                    nn.BatchNorm2d(cfg.policy_channels), nn.ReLU())
        self.p_fc = nn.Linear(cfg.policy_channels * cells, spec.num_actions)
        self.v_conv = nn.Sequential(nn.Conv2d(ch, 4, 1, bias=False), nn.BatchNorm2d(4), nn.ReLU())
        self.v_fc = nn.Sequential(nn.Linear(4 * cells, cfg.value_hidden), nn.ReLU(), nn.Linear(cfg.value_hidden, 1))

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        h = self.body(self.stem(x))
        logits = self.p_fc(self.p_conv(h).flatten(1))
        value = torch.tanh(self.v_fc(self.v_conv(h).flatten(1))).squeeze(1)
        return logits, value


def save_checkpoint(path, net: PolicyValueNet, **extra) -> None:
    torch.save({"config": net.cfg.to_dict(), "state_dict": net.state_dict(), **extra}, path)


def load_checkpoint(path, device: str | torch.device = "cpu") -> tuple[PolicyValueNet, dict]:
    ckpt = torch.load(path, map_location=device, weights_only=False)
    net = PolicyValueNet(NetConfig(**ckpt["config"])).to(device)
    net.load_state_dict(ckpt["state_dict"])
    net.eval()
    return net, ckpt


class Evaluator:
    """numpy の入力をまとめてネットに通し、numpy で返す（MCTS から使う）。

    GPU では CUDA Graphs を使う。ネットの計算は小さな命令（カーネル）が数十個並んだもので、
    1つずつ GPU に送ると、計算そのものより送る手間のほうが大きい（このネットでは1回 約4ms）。
    そこで、決まった大きさの入力についての命令の列を一度「録画」しておき、毎回それを1回で「再生」する。
    入力はいくつかの決まった大きさ（2のべき）に、足りない分を詰めて合わせる。

    録画した命令は、ネットの重みのメモリをそのまま読むので、学習で重みが（同じメモリの上で）
    書き換わっても録り直さなくてよい。BatchNorm は推論用（eval）の動きで録画される。
    """

    def __init__(self, net: PolicyValueNet, device: str | torch.device | None = None, half: bool = False,
                 cuda_graph: bool = True, min_bucket: int = 32) -> None:
        self.net = net
        self.device = torch.device(device) if device else next(net.parameters()).device
        self.half = half and self.device.type == "cuda"
        self.cuda_graph = cuda_graph and self.device.type == "cuda"
        self.min_bucket = min_bucket
        self._graphs: dict[int, tuple] = {}
        net.eval()

    def _bucket(self, n: int) -> int:
        b = self.min_bucket
        while b < n:
            b *= 2
        return b

    def _forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        with torch.autocast(self.device.type, dtype=torch.float16, enabled=self.half):
            return self.net(x)

    def _graph(self, size: int) -> tuple:
        g = self._graphs.get(size)
        if g is None:
            static_in = torch.zeros((size, *self.net.spec.obs_shape), device=self.device)
            stream = torch.cuda.Stream()
            stream.wait_stream(torch.cuda.current_stream())
            with torch.cuda.stream(stream), torch.no_grad():
                for _ in range(3):  # 録画の前に何度か動かして、cuDNN のアルゴリズム選びなどを済ませる
                    self._forward(static_in)
            torch.cuda.current_stream().wait_stream(stream)
            graph = torch.cuda.CUDAGraph()
            with torch.cuda.graph(graph), torch.no_grad():
                logits, value = self._forward(static_in)
            g = self._graphs[size] = (graph, static_in, logits, value)
        return g

    def __call__(self, obs):
        if self.net.training:  # 学習で train() に切り替わっていたら戻す
            self.net.eval()
        n = len(obs)
        if self.cuda_graph and n > 0:
            graph, static_in, logits, value = self._graph(self._bucket(n))
            static_in[:n].copy_(torch.from_numpy(obs))
            graph.replay()
            return logits[:n].float().cpu().numpy(), value[:n].float().cpu().numpy()
        with torch.inference_mode():
            x = torch.from_numpy(obs).to(self.device, non_blocking=True)
            logits, value = self._forward(x)
            return logits.float().cpu().numpy(), value.float().cpu().numpy()
