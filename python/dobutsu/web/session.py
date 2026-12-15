"""対局の状態（1局ぶん）と、画面に送るための JSON への変換。"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import Color, Game, PerfectTable, PerfectValue, PieceType, Position, Searcher, Status
from ..agents import Agent, MoveInfo, create_agent
from ..perfect import default_table_path, describe, get_table, rank_key

LETTER = {
    PieceType.CHICK: "C",
    PieceType.GIRAFFE: "G",
    PieceType.ELEPHANT: "E",
    PieceType.LION: "L",
    PieceType.HEN: "H",
}
HAND_PIECES = (("C", PieceType.CHICK), ("G", PieceType.GIRAFFE), ("E", PieceType.ELEPHANT))
Outcome = PerfectValue.Outcome
OUTCOME_NAME = {
    Outcome.WIN: "win",
    Outcome.LOSS: "loss",
    Outcome.UNKNOWN: "unknown",
    Outcome.NOT_IN_TABLE: "not_in_table",
}


def side_name(color: Color) -> str:
    return "sente" if color == Color.SENTE else "gote"


def status_name(status: Status) -> str:
    return {Status.ONGOING: "ongoing", Status.SENTE_WIN: "sente_win", Status.GOTE_WIN: "gote_win"}[status]


def position_json(pos: Position) -> dict[str, Any]:
    board = []
    for r in range(4):
        row = []
        for c in range(3):
            cell = pos.cell(r * 3 + c)
            row.append(None if cell is None else {"piece": LETTER[cell[1]], "owner": side_name(cell[0])})
        board.append(row)
    hands = {
        side_name(color): {letter: pos.hand(color, pt) for letter, pt in HAND_PIECES}
        for color in (Color.SENTE, Color.GOTE)
    }
    return {
        "sfen": str(pos),
        "board": board,
        "hands": hands,
        "side_to_move": side_name(pos.side_to_move),
        "status": status_name(pos.status),
    }


def perfect_json(v: PerfectValue) -> dict[str, Any]:
    return {"outcome": OUTCOME_NAME[v.outcome], "distance": v.distance, "text": describe(v)}


def flip(v: PerfectValue) -> tuple[Outcome, int]:
    """相手から見た結果を、こちらから見た結果に直す。"""
    if v.outcome == Outcome.WIN:
        return Outcome.LOSS, v.distance
    if v.outcome == Outcome.LOSS:
        return Outcome.WIN, v.distance
    return v.outcome, v.distance


def clone_game(g: Any, ply: int | None = None) -> Any:
    """対局をコピーする（ply を指定するとその手数まで）。AIの思考中に元の対局が変わっても安全にするため。
    動物将棋・京都将棋のどちらの Game でもよい。"""
    c = type(g)(g.start_position, g.repetition_limit)
    for m in g.moves[: g.ply if ply is None else ply]:
        c.play(m)
    return c


def info_json(info: MoveInfo | None) -> dict[str, Any] | None:
    if info is None:
        return None
    return {"score": info.score, "depth": info.depth, "nodes": info.nodes, "seconds": info.seconds, "pv": info.pv,
            "win_in": info.win_in, "comment": info.comment}


# ---------- 完全解析の表（裏で読み込む）----------

class PerfectLoader:
    """完全解析の表を、サーバーの起動後に裏で読み込む（2GB以上あり数秒かかるため）。"""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_table_path()
        self.status = "missing" if not self.path.exists() else "loading"
        self.table: PerfectTable | None = None
        self.error: str | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.status != "loading" or self._thread:
            return
        self._thread = threading.Thread(target=self._load, daemon=True)
        self._thread.start()

    def _load(self) -> None:
        try:
            self.table = get_table(self.path)
            self.status = "ready"
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            self.status = "error"

    @property
    def available(self) -> bool:
        return self.status in ("loading", "ready")


# ---------- 1局ぶんの状態 ----------

@dataclass
class PlayerConfig:
    type: str  # "human" | "ai"
    kind: str | None = None
    params: dict[str, Any] = field(default_factory=dict)

    def make_agent(self, factory: Any = create_agent) -> Agent | None:
        if self.type == "human":
            return None
        if self.type != "ai" or not self.kind:
            raise ValueError(f"invalid player: {self}")
        return factory(self.kind, **self.params)


class GameSession:
    def __init__(self, sid: str, game: Any, players: dict[Color, PlayerConfig], ai_delay: float,
                 variant: Any = None) -> None:
        from .variants import get_variant

        self.id = sid
        self.variant = variant or get_variant("dobutsu")
        self.game = game
        self.ai_delay = ai_delay
        self.ai_info: list[dict[str, Any] | None] = []  # 指し手ごとのAIの思考情報（人の手は None）
        self.thinking = False
        self.paused = False
        self.version = 0  # 状態が変わるたびに増やす（思考中に待ったされたら、その結果を捨てるため）
        self.error: str | None = None
        self.subscribers: set[Any] = set()
        self.task: Any = None
        self.players: dict[Color, PlayerConfig] = {}
        self.agents: dict[Color, Agent | None] = {}
        self.set_players(players)

    def set_players(self, players: dict[Color, PlayerConfig]) -> None:
        agents = {color: cfg.make_agent(self.variant.create_agent) for color, cfg in players.items()}  # 失敗したら何も変えない
        self.players.update(players)
        self.agents.update(agents)
        self.version += 1

    def player_to_move(self) -> PlayerConfig:
        return self.players[self.game.position.side_to_move]

    def ai_to_move(self) -> bool:
        return not self.game.is_over and self.player_to_move().type == "ai"

    def both_ai(self) -> bool:
        return all(p.type == "ai" for p in self.players.values())

    def play_human(self, move: str) -> None:
        if self.game.is_over:
            raise ValueError("対局は終わっています")
        if self.player_to_move().type != "human":
            raise PermissionError("いまはAIの手番です")
        self.game.play(move)  # 不正な手なら ValueError
        self.ai_info.append(None)
        self.version += 1

    def play_ai(self, move: Any, info: MoveInfo) -> None:
        self.game.play(move)
        self.ai_info.append(info_json(info))
        self.version += 1

    def undo(self, plies: int | None) -> None:
        """待った。plies を省略すると、人の手番まで戻す（少なくとも1手）。"""
        if self.game.ply == 0:
            return
        if plies is None:
            self.game.undo()
            if not self.both_ai():
                while self.game.ply > 0 and self.player_to_move().type == "ai":
                    self.game.undo()
        else:
            for _ in range(min(plies, self.game.ply)):
                self.game.undo()
        del self.ai_info[self.game.ply:]
        if self.both_ai():
            self.paused = True
        self.version += 1

    def state(self) -> dict[str, Any]:
        g = self.game
        pos = g.position
        return {
            "id": self.id,
            "variant": self.variant.id,
            "version": self.version,
            "position": self.variant.position_json(pos),
            "positions": [str(p) for p in g.positions],
            "moves": [str(m) for m in g.moves],
            "ply": g.ply,
            "legal_moves": [] if g.is_over else [str(m) for m in pos.legal_moves()],
            "result": status_name(g.result),
            "end_reason": g.end_reason.name.lower(),
            "repetition_warning": not g.is_over and g.repetition_count(pos) >= g.repetition_limit - 1,
            "players": {
                side_name(color): {
                    "type": cfg.type,
                    "kind": cfg.kind,
                    "params": cfg.params,
                    "name": self.agents[color].name if self.agents.get(color) else "人",
                }
                for color, cfg in self.players.items()
            },
            "thinking": self.thinking,
            "paused": self.paused,
            "ai_info": self.ai_info,
            "error": self.error,
        }


# ---------- 解析 ----------

def analyze(game: Game, table: PerfectTable | None, depth: int = 6) -> dict[str, Any]:
    """今の局面の解析: 局面の結果と、合法手それぞれの結果（完全解析と AlphaBeta）。"""
    pos = game.position
    out: dict[str, Any] = {
        "ply": game.ply,
        "perfect_available": table is not None,
        "position": perfect_json(table.probe(pos)) if table else None,
        "moves": [],
    }
    if game.is_over:
        return out
    search = {str(r.move): r.score for r in Searcher(18).analyze_game(game, depth)}
    perfect = {str(mv.move): mv for mv in table.move_values(pos)} if table else {}
    rows = []
    for m in pos.legal_moves():
        key = str(m)
        rep = game.would_lose_by_repetition(m)
        row: dict[str, Any] = {"move": key, "search_score": search.get(key), "repetition_loss": rep}
        if key in perfect:
            mv = perfect[key]
            row["perfect"] = perfect_json(mv.value)
            row["rank"] = (0, 0) if rep else rank_key(mv)
        else:
            row["perfect"] = None
            row["rank"] = (0, 0)
        rows.append(row)
    if table:
        rows.sort(key=lambda r: (r["rank"], r["search_score"] or 0), reverse=True)
        top = rows[0]["rank"] if rows else None
        for r in rows:
            r["best"] = r["rank"] == top
    else:
        rows.sort(key=lambda r: r["search_score"] or 0, reverse=True)
        for r in rows:
            r["best"] = r["search_score"] == rows[0]["search_score"]
    for r in rows:
        del r["rank"]
    out["moves"] = rows
    return out


def review(game: Game, table: PerfectTable | None) -> dict[str, Any]:
    """対局の振り返り: 各局面の結果（先手から見て）と、勝敗が入れ替わった手。"""
    if table is None:
        return {"available": False, "points": [], "mistakes": []}
    positions = game.positions
    points = []
    for i, pos in enumerate(positions):
        v = table.probe(pos)
        outcome, dist = (v.outcome, v.distance) if pos.side_to_move == Color.SENTE else flip(v)
        points.append({"ply": i, "outcome": OUTCOME_NAME[outcome], "distance": dist})
    mistakes = []
    for i, mv in enumerate(game.moves):
        before = table.probe(positions[i])
        after_outcome, after_dist = flip(table.probe(positions[i + 1]))  # 指した側から見た、指した後の結果
        mover = side_name(positions[i].side_to_move)
        kind = None
        if before.outcome == Outcome.WIN and after_outcome != Outcome.WIN:
            kind = "missed_win"
            text = "勝ちを逃した手" if after_outcome == Outcome.UNKNOWN else "勝ちから負けになった手"
        elif before.outcome == Outcome.UNKNOWN and after_outcome == Outcome.LOSS:
            kind = "lost"
            text = f"この手で負けが決まった（{after_dist}手で決着）"
        if kind:
            mistakes.append({
                "ply": i + 1, "move": str(mv), "mover": mover, "kind": kind, "text": text,
                "before": perfect_json(before),
            })
    return {"available": True, "points": points, "mistakes": mistakes}
