"""強化学習の下準備（動物将棋・京都将棋で共通）。

- encoding: 局面をニューラルネットの入力（手番側から見た平面の束）に、手を行動番号に直す
- env:      1局を「行動番号を渡すと次の局面と報酬が返る」形で扱う環境
- selfplay: AI同士を対局させて、学習用のデータ（入力・指した手・勝敗）を保存する

学習そのもの（PyTorch のモデルと学習ループ）は、GPU のあるデスクトップPCで動かす想定。
numpy が必要（uv sync で dev 依存として入る）。
"""

from .encoding import SPECS, GameSpec, get_spec
from .env import GameEnv, StepResult

__all__ = ["SPECS", "GameEnv", "GameSpec", "StepResult", "get_spec"]
