"""強化学習（AlphaZero型）で学習したネット＋MCTS で指すAI。PyTorch は要らない。

ネットの推論も MCTS も C++（core/include/rl/）で動く。重みは models/alphazero_<game>.bin
（python -m dobutsu.rl.export で、学習したチェックポイントから書き出したもの）。ブラウザ版と同じファイル・同じ計算。
動物将棋・京都将棋のどちらでも使える（重みのファイルに、どちらのゲーム用かが書いてある）。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from .. import _core
from .base import Agent, MoveInfo

from ..paths import models_dir

MODELS_DIR = models_dir()
MODEL_PATH = MODELS_DIR / "alphazero_dobutsu.bin"


def model_path(game: str = "dobutsu") -> Path:
    return MODELS_DIR / f"alphazero_{game}.bin"


@lru_cache(maxsize=4)
def load_net(path: str) -> _core.AZNet:
    return _core.AZNet(Path(path).read_bytes())


def model_available(game: str = "dobutsu") -> bool:
    return model_path(game).is_file()


class AlphaZeroNetAgent(Agent):
    kind = "alphazero"

    def __init__(self, simulations: int = 200, model: str | Path | None = None, seed: int = 0,
                 game: str = "dobutsu", time_limit: float = 0.0, solver: bool = True) -> None:
        """time_limit（秒）が正なら、その時間で読むのをやめる（simulations は上限）。

        solver が True なら、勝ち負けが確定した局面を確定した値として扱う（MCTS-Solver）。
        確定した勝ちは最短で詰める（負けが確定した局面は、ふつうに訪問回数で選ぶ）。False ならこれまでどおりの MCTS。
        """
        super().__init__()
        self.solver = bool(solver)
        self.simulations = max(1, int(simulations))
        self.time_limit = float(time_limit)
        self.model = Path(model) if model else model_path(game)
        if not self.model.is_file():
            raise FileNotFoundError(f"学習したネットがありません: {self.model}")
        self.net = load_net(str(self.model))
        if self.net.game != game:
            raise ValueError(f"{self.model} は {self.net.game} 用のネットです（{game} では使えません）")
        self._search = _core.kyoto.az_search if game == "kyoto" else _core.az_search
        self.seed = seed

    @property
    def name(self) -> str:
        extra = "" if self.solver else ",solver=off"
        if self.time_limit > 0:
            return f"alphazero({self.time_limit:g}s{extra})"
        return f"alphazero(sims={self.simulations}{extra})"

    def select_move(self, game: Any) -> Any:
        r = self._search(self.net, game.position, list(game.keys), self.simulations, self.seed, self.time_limit,
                         self.solver)
        self.last_info = MoveInfo(score=int(round(r["q"] * 1000)), nodes=int(r["visits"]), pv=[str(m) for m in r["pv"]],
                                  win_in=int(r["dist"]) if r["proof"] == 1 else None)
        return r["move"]


ALPHAGO_MODEL_PATH = MODELS_DIR / "alphago_dobutsu.bin"


class AlphaGoNetAgent(AlphaZeroNetAgent):
    """完全解析の手を教師あり学習でまね、そこから自己対戦の強化学習で鍛えたネット＋MCTS（動物将棋）。

    しくみ（ネット・MCTS・重みの形式）は AlphaZero型と同じで、重みだけが違う（models/alphago_dobutsu.bin）。
    """

    kind = "alphago"

    def __init__(self, simulations: int = 200, model: str | Path | None = None, seed: int = 0,
                 time_limit: float = 0.0, solver: bool = True) -> None:
        super().__init__(simulations, model or ALPHAGO_MODEL_PATH, seed, "dobutsu", time_limit, solver)

    @property
    def name(self) -> str:
        extra = "" if self.solver else ",solver=off"
        if self.time_limit > 0:
            return f"alphago({self.time_limit:g}s{extra})"
        return f"alphago(sims={self.simulations}{extra})"


def alphago_available() -> bool:
    return ALPHAGO_MODEL_PATH.is_file()
