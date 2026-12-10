"""完全解析の表の読み込みと、表を使った手の選び方。

表は数GBあるので、1つのプロセスで1回だけ読み込んで使い回す。
置き場所は環境変数 DOBUTSU_PERFECT_TABLE、なければ <リポジトリ>/data/perfect.bin。
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

from ._core import Game, Move, MoveValue, PerfectTable, PerfectValue

Outcome = PerfectValue.Outcome

_lock = threading.Lock()
_tables: dict[Path, PerfectTable] = {}


def default_table_path() -> Path:
    env = os.environ.get("DOBUTSU_PERFECT_TABLE")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2] / "data" / "perfect.bin"


def get_table(path: str | os.PathLike | None = None) -> PerfectTable:
    """表を読み込む（2回目からは読み込み済みのものを返す）。"""
    p = Path(path) if path else default_table_path()
    p = p.resolve()
    with _lock:
        if p not in _tables:
            if not p.exists():
                raise FileNotFoundError(
                    f"完全解析の表がありません: {p}\n"
                    "  uv run dobutsu-solve  で作ってください（数分かかります）"
                )
            _tables[p] = PerfectTable.load(str(p))
        return _tables[p]


def rank_key(mv: MoveValue) -> tuple[int, int]:
    """手の良さ（大きいほど良い）。勝ちは早いほど、負けは遅いほど良い。"""
    v = mv.value
    if v.outcome == Outcome.WIN:
        return (3, -v.distance)
    if v.outcome in (Outcome.UNKNOWN, Outcome.NOT_IN_TABLE):
        return (2, 0)
    return (1, v.distance)  # LOSS


def ranked_moves(table: PerfectTable, game: Game) -> list[tuple[MoveValue, tuple[int, int]]]:
    """合法手を良い順に並べる。千日手で負けになる手はいちばん悪い扱いにする。"""
    out = []
    for mv in table.move_values(game.position):
        key = (0, 0) if game.would_lose_by_repetition(mv.move) else rank_key(mv)
        out.append((mv, key))
    out.sort(key=lambda x: x[1], reverse=True)
    return out


def best_moves(table: PerfectTable, game: Game) -> list[Move]:
    """最善手（同じ良さの手が複数あればすべて）。"""
    ranked = ranked_moves(table, game)
    if not ranked:
        return []
    top = ranked[0][1]
    return [mv.move for mv, key in ranked if key == top]


def describe(value: PerfectValue) -> str:
    """結果を日本語で（手番側から見て）。"""
    if value.outcome == Outcome.WIN:
        return f"勝ち（{value.distance}手で決着）"
    if value.outcome == Outcome.LOSS:
        return f"負け（{value.distance}手で決着）"
    if value.outcome == Outcome.UNKNOWN:
        return "どちらも勝ちに持ち込めない"
    return "表にない局面"
