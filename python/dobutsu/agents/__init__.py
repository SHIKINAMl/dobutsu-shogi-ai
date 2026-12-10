"""AIの一覧。名前とパラメータから AI を作れる。

    from dobutsu.agents import create_agent
    ai = create_agent("alphabeta", depth=6)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .base import Agent, MoveInfo
from .perfect import PerfectAgent
from .search import AlphaBetaAgent, MinimaxAgent
from .simple import GreedyAgent, RandomAgent
from .teacher import TeacherAgent

AGENTS: dict[str, type[Agent]] = {
    "random": RandomAgent,
    "greedy": GreedyAgent,
    "minimax": MinimaxAgent,
    "alphabeta": AlphaBetaAgent,
    "perfect": PerfectAgent,  # 完全解析の表が必要（uv run dobutsu-solve）
    "teacher": TeacherAgent,  # 完全解析の表が必要
}

# 完全解析の表がないと使えないAI
NEEDS_PERFECT_TABLE = {"perfect", "teacher"}


@dataclass
class ParamSpec:
    """GUIのスライダーやチェックボックスを作るための、パラメータの説明。"""

    name: str
    label: str
    type: str  # "int" | "float" | "bool"
    default: Any
    min: float | None = None
    max: float | None = None
    step: float | None = None


@dataclass
class AgentSpec:
    kind: str
    label: str
    description: str
    params: list[ParamSpec] = field(default_factory=list)
    needs_perfect_table: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


AGENT_SPECS: list[AgentSpec] = [
    AgentSpec("random", "ランダム", "合法手からランダムに選ぶ。いちばん弱い。"),
    AgentSpec("greedy", "1手読み", "1手先だけを評価関数で比べる。"),
    AgentSpec("minimax", "Minimax", "決めた深さまで、すべての手を読む（枝刈りなし）。",
              [ParamSpec("depth", "読む深さ", "int", 3, 1, 5, 1)]),
    AgentSpec("alphabeta", "AlphaBeta", "αβ探索。置換表・手の並べ替え・静止探索つき。",
              [ParamSpec("depth", "読む深さ", "int", 6, 1, 20, 1),
               ParamSpec("time_limit", "1手の時間（秒、0で無制限）", "float", 0.0, 0.0, 5.0, 0.1)]),
    AgentSpec("teacher", "指導用AI", "完全解析をもとに、最善手を指す確率を調整できる。",
              [ParamSpec("accuracy", "最善手を指す確率", "float", 0.7, 0.0, 1.0, 0.05)], True),
    AgentSpec("perfect", "Perfect（完全解析）", "全局面の解析結果を引いて、つねに最善手を指す。", [], True),
]


def create_agent(kind: str, **params: Any) -> Agent:
    try:
        cls = AGENTS[kind]
    except KeyError:
        raise ValueError(f"unknown agent '{kind}'. choose from: {', '.join(AGENTS)}") from None
    if kind == "alphabeta" and params.get("time_limit") == 0:
        params["time_limit"] = None
    return cls(**params)


__all__ = [
    "AGENTS",
    "AGENT_SPECS",
    "NEEDS_PERFECT_TABLE",
    "Agent",
    "AgentSpec",
    "AlphaBetaAgent",
    "GreedyAgent",
    "MinimaxAgent",
    "MoveInfo",
    "ParamSpec",
    "PerfectAgent",
    "RandomAgent",
    "TeacherAgent",
    "create_agent",
]
