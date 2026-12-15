"""AIの一覧。名前とパラメータから AI を作れる。

    from dobutsu.agents import create_agent
    ai = create_agent("alphabeta", depth=6)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .alphazero import AlphaGoNetAgent, AlphaZeroNetAgent, alphago_available, model_available
from .base import Agent, MoveInfo
from .perfect import PerfectAgent
from .llm import LLMAgent
from .pure_mcts import PureMCTSAgent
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
    "mcts": PureMCTSAgent,  # ネットを使わない純粋な MCTS
    "llm": LLMAgent,  # 言語モデルに手を選ばせる（Ollama か Claude の API）
    "alphazero": AlphaZeroNetAgent,  # 強化学習で学習したネット（models/alphazero_dobutsu.bin）
    "alphago": AlphaGoNetAgent,  # 完全解析をまねてから強化学習したネット（models/alphago_dobutsu.bin）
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


# 強化学習AI（AlphaZero型・AlphaGo型）の、MCTS-Solver を使うかの切り替え（画面のチェックボックス）。
# オフにすると、これまでどおりの MCTS（勝ち負けが確定しても平均の値で扱う）になる
SOLVER_PARAM = ParamSpec("solver", "詰みを読み切る（MCTS-Solver）", "bool", True)

AGENT_SPECS: list[AgentSpec] = [
    AgentSpec("random", "ランダム", "指せる手からでたらめに選ぶ。いちばん弱い。"),
    AgentSpec("greedy", "1手読み", "1手先だけを見て、駒の損得などで手を選ぶ。"),
    AgentSpec("minimax", "Minimax", "決めた手数先まで、すべての手を読む。",
              [ParamSpec("depth", "読む深さ", "int", 3, 1, 5, 1)]),
    AgentSpec("alphabeta", "AlphaBeta", "むだな読みを省いて深く読む。探索AIでいちばん強い。",
              [ParamSpec("depth", "読む深さ", "int", 6, 1, 20, 1),
               ParamSpec("time_limit", "1手の時間（秒）", "float", 0.0, 0.0, 5.0, 0.1)]),
    AgentSpec("mcts", "純粋なMCTS（ネットなし）", "ネットを使わず、でたらめに終局まで指した勝率だけで手を選ぶ。学習が要らない。読む回数が多いほど強い。",
              [ParamSpec("simulations", "読む回数", "int", 1000, 10, 20000, 10),
               ParamSpec("playouts", "1局面のでたらめな対局の数", "int", 4, 1, 32, 1), SOLVER_PARAM]),
    AgentSpec("llm", "LLM（言語モデル）", "局面を文章で渡し、言語モデルに手と理由を答えさせる。強くはないが、理由を言葉で説明する。"
              "環境変数 DOBUTSU_LLM で ollama（無料・既定）か anthropic（自分のキー・有料）を選ぶ。",
              [ParamSpec("smart", "賢いモデルを使う（料金が上がる）", "bool", False),
               ParamSpec("max_calls", "1局で呼ぶ回数の上限", "int", 60, 1, 300, 1)]),
    AgentSpec("teacher", "手加減AI", "決めた割合だけ完全解析の最善手を指し、それ以外は決めた深さまで読んで指す。強さを調整できる。",
              [ParamSpec("accuracy", "完全解析どおりに指す割合", "float", 0.7, 0.0, 1.0, 0.05),
               ParamSpec("depth", "外したときの読みの深さ", "int", 3, 1, 6, 1)], True),
    AgentSpec("perfect", "Perfect（完全解析）", "全局面の解析結果から、つねに最善手を指す。最強。", [], True),
]

# 強化学習AI（学習したネットの重みファイルがあるときだけ）
if model_available():
    AGENT_SPECS.append(AgentSpec(
        "alphazero", "AlphaZero型（強化学習）",
        "自己対戦だけで学んだニューラルネットの直感で、決めた回数だけ先を読む。読む回数が多いほど強い。",
        [ParamSpec("simulations", "読む回数", "int", 200, 1, 1600, 1), SOLVER_PARAM]))
if alphago_available():
    AGENT_SPECS.append(AgentSpec(
        "alphago", "AlphaGo型（完全解析＋強化学習）",
        "完全解析の最善手をまねて学んだあと、自己対戦で鍛えたニューラルネットの直感で、決めた回数だけ先を読む。",
        [ParamSpec("simulations", "読む回数", "int", 200, 1, 1600, 1), SOLVER_PARAM]))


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
    "SOLVER_PARAM",
    "AlphaGoNetAgent",
    "AlphaZeroNetAgent",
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
