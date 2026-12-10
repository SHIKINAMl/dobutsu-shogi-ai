"""京都将棋。ルールと探索の本体は C++ コア（dobutsu._core.kyoto）。

    from dobutsu.kyoto import Game, Position
    g = Game()
    g.play("E5E4")          # 歩が進んで飛になる

手番・勝敗の型（Color, Status）は動物将棋と共通。
"""

from .._core import Color, Status
from .._core import kyoto as _k

COLS = _k.COLS
MATE = _k.MATE
MATE_BOUND = _k.MATE_BOUND
NUM_ACTIONS = _k.NUM_ACTIONS
NUM_SQUARES = _k.NUM_SQUARES
ROWS = _k.ROWS
EndReason = _k.EndReason
Face = _k.Face
Game = _k.Game
Move = _k.Move
Position = _k.Position
RootMoveScore = _k.RootMoveScore
Searcher = _k.Searcher
SearchOptions = _k.SearchOptions
SearchResult = _k.SearchResult
evaluate = _k.evaluate
face_letter = _k.face_letter
face_value = _k.face_value
hand_value = _k.hand_value
parse_square = _k.parse_square
perft = _k.perft
square_name = _k.square_name

#: 持ち駒の組（hand() の kind の順）。表の面と裏の面
HAND_KINDS = ((Face.PAWN, Face.ROOK), (Face.TOKIN, Face.LANCE), (Face.SILVER, Face.BISHOP), (Face.GOLD, Face.KNIGHT))


def win_for(color: Color) -> Status:
    return Status.SENTE_WIN if color == Color.SENTE else Status.GOTE_WIN


__all__ = [
    "COLS",
    "HAND_KINDS",
    "MATE",
    "MATE_BOUND",
    "NUM_ACTIONS",
    "NUM_SQUARES",
    "ROWS",
    "Color",
    "EndReason",
    "Face",
    "Game",
    "Move",
    "Position",
    "RootMoveScore",
    "Searcher",
    "SearchOptions",
    "SearchResult",
    "Status",
    "evaluate",
    "face_letter",
    "face_value",
    "hand_value",
    "parse_square",
    "perft",
    "square_name",
    "win_for",
]
