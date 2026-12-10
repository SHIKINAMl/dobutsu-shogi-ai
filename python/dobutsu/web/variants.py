"""ゲームの種類（動物将棋・京都将棋）ごとの違いをまとめる。

サーバーの対局の進め方（session.py・app.py）は共通で、盤面の JSON・AI の一覧・解析だけが違う。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .. import Color
from .. import kyoto as ky
from ..agents import AGENT_SPECS, AgentSpec, create_agent
from ..agents.base import Agent
from ..kyoto import agents as ky_agents


def side_name(color: Color) -> str:
    return "sente" if color == Color.SENTE else "gote"


def status_name(status: Any) -> str:
    return {0: "ongoing", 1: "sente_win", 2: "gote_win"}[int(status)]


@dataclass
class Variant:
    id: str
    game_cls: type
    position_cls: type
    agent_specs: list[AgentSpec]
    create_agent: Callable[..., Agent]
    position_json: Callable[[Any], dict[str, Any]]
    uses_perfect_table: bool

    def new_game(self, start: str | None) -> Any:
        pos = self.position_cls.from_string(start) if start else self.position_cls.initial()
        return self.game_cls(pos)


# ---------- 京都将棋 ----------

KYOTO_HAND_LETTERS = "PTSG"  # 持ち駒の組（表の面の文字）


def kyoto_position_json(pos: ky.Position) -> dict[str, Any]:
    board = []
    for r in range(ky.ROWS):
        row = []
        for c in range(ky.COLS):
            cell = pos.cell(r * ky.COLS + c)
            row.append(None if cell is None else {"piece": ky.face_letter(cell[1]), "owner": side_name(cell[0])})
        board.append(row)
    hands = {
        side_name(color): {letter: pos.hand(color, k) for k, letter in enumerate(KYOTO_HAND_LETTERS)}
        for color in (Color.SENTE, Color.GOTE)
    }
    return {
        "sfen": str(pos),
        "board": board,
        "hands": hands,
        "side_to_move": side_name(pos.side_to_move),
        "status": status_name(pos.status),
        "in_check": pos.in_check,
    }


def kyoto_analyze(game: ky.Game, depth: int = 4) -> dict[str, Any]:
    """京都将棋の解析: 合法手それぞれの AlphaBeta の評価値（完全解析はない）。"""
    out: dict[str, Any] = {"ply": game.ply, "perfect_available": False, "position": None, "moves": []}
    if game.is_over:
        return out
    rows = ky.Searcher(18).analyze_game(game, depth)
    top = rows[0].score if rows else None
    out["moves"] = [
        {"move": str(r.move), "search_score": r.score, "repetition_loss": game.would_lose_by_repetition(r.move),
         "perfect": None, "best": r.score == top}
        for r in rows
    ]
    return out


def _dobutsu_variant() -> Variant:
    from .. import Game, Position
    from .session import position_json

    return Variant("dobutsu", Game, Position, AGENT_SPECS, create_agent, position_json, True)


def _kyoto_variant() -> Variant:
    return Variant("kyoto", ky.Game, ky.Position, ky_agents.AGENT_SPECS, ky_agents.create_agent,
                   kyoto_position_json, False)


_VARIANTS: dict[str, Variant] = {}


def get_variant(name: str) -> Variant:
    if not _VARIANTS:
        _VARIANTS["dobutsu"] = _dobutsu_variant()
        _VARIANTS["kyoto"] = _kyoto_variant()
    try:
        return _VARIANTS[name]
    except KeyError:
        raise ValueError(f"unknown game: {name}") from None
