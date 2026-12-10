"""動物将棋AI。ルールと探索の本体は C++ コア（dobutsu._core）。"""

from ._core import (
    KNOWN_WIN,
    MATE,
    MATE_BOUND,
    NUM_ACTIONS,
    NUM_SQUARES,
    Color,
    EndReason,
    EvalWeights,
    Game,
    Move,
    MoveValue,
    PerfectTable,
    PerfectValue,
    PieceType,
    Position,
    RootMoveScore,
    Searcher,
    SearchOptions,
    SearchResult,
    SolveStats,
    Status,
    evaluate,
    hand_value,
    parse_square,
    perft,
    piece_value,
    square_name,
)


def win_for(color: Color) -> Status:
    """color の勝ちを表す Status。"""
    return Status.SENTE_WIN if color == Color.SENTE else Status.GOTE_WIN


__all__ = [
    "KNOWN_WIN",
    "MATE",
    "MATE_BOUND",
    "NUM_ACTIONS",
    "NUM_SQUARES",
    "Color",
    "EndReason",
    "EvalWeights",
    "Game",
    "Move",
    "MoveValue",
    "PerfectTable",
    "PerfectValue",
    "PieceType",
    "Position",
    "RootMoveScore",
    "Searcher",
    "SearchOptions",
    "SearchResult",
    "SolveStats",
    "Status",
    "evaluate",
    "hand_value",
    "parse_square",
    "perft",
    "piece_value",
    "square_name",
    "win_for",
]
