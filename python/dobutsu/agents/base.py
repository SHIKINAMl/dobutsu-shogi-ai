"""すべてのAIが共通で持つインターフェース。

GUI・対局サーバーへの接続・総当たり戦のどこからでも、AIを同じ形で呼べるようにする。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from .. import Game, Move


@dataclass
class MoveInfo:
    """AIが手を選んだときの情報。GUIの解説パネルやログに出す。"""

    score: int | None = None  # 手番側から見た評価値
    depth: int | None = None  # 読んだ深さ
    nodes: int | None = None  # 探索した局面数
    seconds: float | None = None
    pv: list[str] = field(default_factory=list)  # 読み筋
    comment: str | None = None  # AI のひとこと（LLM が答えた理由など）
    win_in: int | None = None  # 勝ちを読み切ったときの、決着までの手数（強化学習AIの MCTS-Solver）


class Agent(ABC):
    """AIの基底クラス。select_move() だけ実装すればよい。"""

    #: AIの種類の名前（"alphabeta" など）
    kind: str = "agent"

    def __init__(self) -> None:
        self.last_info = MoveInfo()

    @property
    def name(self) -> str:
        """表示用の名前（パラメータを含む）。"""
        return self.kind

    @abstractmethod
    def select_move(self, game: Game) -> Move:
        """対局 game の今の局面で指す手を返す。game は変更しない。

        game には開始局面からの手順が入っているので、千日手の判定にも使える。
        """

    def reset(self) -> None:
        """新しい対局を始める前に呼ばれる。"""

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.name}>"
