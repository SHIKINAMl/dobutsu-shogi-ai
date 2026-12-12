"""局面と手を、ニューラルネットで扱える形に直す。

入力は「手番側から見た向き」にそろえる（後手番なら盤を180度回して先手と後手を入れ替える）。
こうすると、ネットは常に「自分が下側で、上へ向かって指す」局面だけを学べばよい。

入力の平面（チャンネル × 行 × 列）:
    自分の駒（駒の種類・面ごとに1枚） → 相手の駒（同じ並び） → 自分の持ち駒（種類ごとに、枚数/最大枚数で塗る） → 相手の持ち駒

行動番号は C++ の Move.id と同じ（移動元 × マス数 + 移動先。移動元がマス数以上なら持ち駒を打つ手）。
ただし手番側から見た向きでの番号にする（後手番ではマスを 180 度回した番号）。
    動物将棋: 15 × 12 = 180 通り、京都将棋: 33 × 25 = 825 通り
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from .. import Color, Game, Move, Position
from .. import kyoto as ky


@dataclass(frozen=True)
class GameSpec:
    name: str
    rows: int
    cols: int
    piece_types: tuple[Any, ...]  # 盤の駒の種類（面）。平面の並び
    hand_kinds: int
    hand_max: int                 # 持ち駒1種類の最大枚数
    num_actions: int
    game_cls: type
    position_cls: type
    move_cls: type

    @property
    def squares(self) -> int:
        return self.rows * self.cols

    @property
    def planes(self) -> int:
        return 2 * len(self.piece_types) + 2 * self.hand_kinds

    @property
    def obs_shape(self) -> tuple[int, int, int]:
        return (self.planes, self.rows, self.cols)

    def hand_count(self, pos: Any, color: Color, kind: int) -> int:
        if self.name == "dobutsu":
            from .. import PieceType

            return pos.hand(color, PieceType(kind))
        return pos.hand(color, kind)


def _dobutsu_spec() -> GameSpec:
    from .. import NUM_ACTIONS, PieceType

    types = (PieceType.CHICK, PieceType.GIRAFFE, PieceType.ELEPHANT, PieceType.LION, PieceType.HEN)
    return GameSpec("dobutsu", 4, 3, types, 3, 2, NUM_ACTIONS, Game, Position, Move)


def _kyoto_spec() -> GameSpec:
    F = ky.Face
    faces = (F.PAWN, F.ROOK, F.TOKIN, F.LANCE, F.SILVER, F.BISHOP, F.GOLD, F.KNIGHT, F.KING)
    return GameSpec("kyoto", 5, 5, faces, 4, 2, ky.NUM_ACTIONS, ky.Game, ky.Position, ky.Move)


SPECS: dict[str, GameSpec] = {"dobutsu": _dobutsu_spec(), "kyoto": _kyoto_spec()}


def get_spec(name: str) -> GameSpec:
    try:
        return SPECS[name]
    except KeyError:
        raise ValueError(f"unknown game: {name} (dobutsu / kyoto)") from None


def oriented(pos: Any) -> Any:
    """手番側から見た向きの局面（後手番なら180度回す）。"""
    return pos.rotated() if pos.side_to_move == Color.GOTE else pos


def encode(spec: GameSpec, pos: Any) -> np.ndarray:
    """局面を (planes, rows, cols) の float32 配列にする。手番側から見た向き。"""
    p = oriented(pos)
    n = len(spec.piece_types)
    index = {t: i for i, t in enumerate(spec.piece_types)}
    out = np.zeros(spec.obs_shape, dtype=np.float32)
    for sq in range(spec.squares):
        cell = p.cell(sq)
        if cell is None:
            continue
        color, piece = cell
        plane = index[piece] + (0 if color == Color.SENTE else n)  # 回した後は、手番側が先手
        out[plane, sq // spec.cols, sq % spec.cols] = 1.0
    for k in range(spec.hand_kinds):
        out[2 * n + k] = spec.hand_count(p, Color.SENTE, k) / spec.hand_max
        out[2 * n + spec.hand_kinds + k] = spec.hand_count(p, Color.GOTE, k) / spec.hand_max
    return out


def _rotate_action(spec: GameSpec, a: int) -> int:
    """行動番号のマスを180度回す（打つ手の駒の種類はそのまま）。2回で元に戻る。"""
    s = spec.squares
    frm, to = divmod(a, s)
    if frm < s:
        frm = s - 1 - frm
    return frm * s + (s - 1 - to)


def move_to_action(spec: GameSpec, pos: Any, move: Any) -> int:
    """局面 pos での手 move を、手番側から見た向きの行動番号にする。"""
    return _rotate_action(spec, move.id) if pos.side_to_move == Color.GOTE else move.id


def action_to_move(spec: GameSpec, pos: Any, action: int) -> Any:
    """手番側から見た向きの行動番号を、局面 pos での手に戻す（合法かどうかは確かめない）。"""
    a = _rotate_action(spec, action) if pos.side_to_move == Color.GOTE else action
    return spec.move_cls.from_id(a)


def legal_actions(spec: GameSpec, pos: Any) -> tuple[list[Any], np.ndarray]:
    """合法手と、それぞれの行動番号（手番側から見た向き）。"""
    moves = pos.legal_moves()
    return moves, np.array([move_to_action(spec, pos, m) for m in moves], dtype=np.int64)


def mirror_action_perm(spec: GameSpec) -> np.ndarray:
    """盤を左右反転したときの行動番号の対応表。perm[a] が反転後の番号。

    ルールは左右対称なので、反転した局面の入力は obs[..., ::-1]、方策は policy[perm] の位置に移る
    （new_policy[perm] = policy）。学習データを2倍に増やすのに使う。
    """
    s, c = spec.squares, spec.cols

    def mirror_sq(sq: int) -> int:
        return (sq // c) * c + (c - 1 - sq % c)

    perm = np.empty(spec.num_actions, dtype=np.int64)
    for a in range(spec.num_actions):
        frm, to = divmod(a, s)
        perm[a] = (mirror_sq(frm) if frm < s else frm) * s + mirror_sq(to)
    return perm


def legal_mask(spec: GameSpec, pos: Any) -> np.ndarray:
    """合法手に当たる行動番号だけ True の配列（長さ num_actions）。"""
    mask = np.zeros(spec.num_actions, dtype=bool)
    for m in pos.legal_moves():
        mask[move_to_action(spec, pos, m)] = True
    return mask
