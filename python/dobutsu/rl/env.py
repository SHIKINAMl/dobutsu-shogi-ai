"""強化学習用の環境。Gym に似た形で、1局を行動番号で進める。

    env = GameEnv("kyoto", max_plies=200)
    obs, mask = env.reset()
    while True:
        a = np.random.choice(np.flatnonzero(mask))
        r = env.step(a)
        if r.done:
            break
        obs, mask = r.obs, r.mask

報酬は「その手を指した側から見て」勝ちなら +1、負けなら -1、それ以外は 0。
手数が max_plies に達したら引き分け（truncated=True、報酬 0）として打ち切る。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .. import Color, Status
from .encoding import GameSpec, action_to_move, encode, get_spec, legal_mask


@dataclass
class StepResult:
    obs: np.ndarray       # 次の手番側から見た入力
    mask: np.ndarray      # 次の手番側の合法手
    reward: float         # 今指した側から見た報酬
    done: bool
    truncated: bool       # 手数の上限で打ち切った
    winner: Color | None  # 勝った側（引き分け・続行中は None）


class GameEnv:
    def __init__(self, game: str = "dobutsu", max_plies: int = 300, repetition_limit: int = 3) -> None:
        self.spec: GameSpec = get_spec(game)
        self.max_plies = max_plies
        self.repetition_limit = repetition_limit
        self.game: Any = None
        self.done = True

    def reset(self, start: Any = None) -> tuple[np.ndarray, np.ndarray]:
        pos = start if start is not None else self.spec.position_cls.initial()
        self.game = self.spec.game_cls(pos, self.repetition_limit)
        self.done = False
        return self.observe()

    def observe(self) -> tuple[np.ndarray, np.ndarray]:
        pos = self.game.position
        return encode(self.spec, pos), legal_mask(self.spec, pos)

    @property
    def to_move(self) -> Color:
        return self.game.position.side_to_move

    def step(self, action: int) -> StepResult:
        if self.done:
            raise RuntimeError("the game is over; call reset()")
        mover = self.to_move
        move = action_to_move(self.spec, self.game.position, int(action))
        self.game.play(move)  # 不正な手なら ValueError
        obs, mask = self.observe()
        self.done = self.game.is_over or self.game.ply >= self.max_plies
        if self.game.is_over:
            winner = Color.SENTE if self.game.result == Status.SENTE_WIN else Color.GOTE
            return StepResult(obs, mask, 1.0 if winner == mover else -1.0, True, False, winner)
        if self.game.ply >= self.max_plies:
            return StepResult(obs, mask, 0.0, True, True, None)
        return StepResult(obs, mask, 0.0, False, False, None)
