"""京都将棋のAI: Random・Greedy（1手読み）・Minimax・AlphaBeta。

動物将棋のAIと同じ Agent の形（select_move(game)）なので、GUI や AI同士の対局でそのまま使える。
"""

from __future__ import annotations

import random
from functools import partial
from typing import Any

from ..agents import SOLVER_PARAM, AgentSpec, ParamSpec
from ..agents.alphazero import AlphaZeroNetAgent, model_available
from ..agents.base import Agent, MoveInfo
from ..agents.llm import LLMAgent
from ..agents.pure_mcts import PureMCTSAgent
from . import MATE, Game, Move, Searcher, SearchOptions, evaluate


class RandomAgent(Agent):
    """合法手から一様にランダムに選ぶ。"""

    kind = "random"

    def __init__(self, seed: int | None = None) -> None:
        super().__init__()
        self.rng = random.Random(seed)

    def select_move(self, game: Game) -> Move:
        moves = game.position.legal_moves()
        if not moves:
            raise ValueError("no legal move")
        self.last_info = MoveInfo()
        return self.rng.choice(moves)


class GreedyAgent(Agent):
    """1手だけ先を読み、評価関数がいちばん高い手を選ぶ（詰ませる手があれば必ず指す）。"""

    kind = "greedy"

    def __init__(self, seed: int | None = None) -> None:
        super().__init__()
        self.rng = random.Random(seed)

    def move_scores(self, game: Game) -> list[tuple[Move, int]]:
        pos = game.position
        scores = []
        for m in pos.legal_moves():
            if game.would_lose_by_repetition(m):
                v = -MATE
            else:
                child = pos.after(m)
                v = MATE if child.is_terminal else -evaluate(child)  # 子が終局なら詰ませた
            scores.append((m, v))
        return scores

    def select_move(self, game: Game) -> Move:
        scores = self.move_scores(game)
        if not scores:
            raise ValueError("no legal move")
        best = max(v for _, v in scores)
        self.last_info = MoveInfo(score=best, depth=1, nodes=len(scores))
        return self.rng.choice([m for m, v in scores if v == best])


class _SearchAgent(Agent):
    def __init__(self, options: SearchOptions, tt_size_log2: int = 20) -> None:
        super().__init__()
        self.options = options
        self.searcher = Searcher(tt_size_log2)

    def select_move(self, game: Game) -> Move:
        r = self.searcher.search_game(game, self.options)
        if r.best_move is None:
            raise ValueError("no legal move")
        self.last_info = MoveInfo(score=r.score, depth=r.depth, nodes=r.nodes, seconds=r.seconds,
                                  pv=[str(m) for m in r.pv])
        return r.best_move

    def reset(self) -> None:
        self.searcher.clear()


class MinimaxAgent(_SearchAgent):
    """深さ depth まで、すべての手を読む（枝刈りなし）。"""

    kind = "minimax"

    def __init__(self, depth: int = 2) -> None:
        super().__init__(SearchOptions(max_depth=depth, alphabeta=False))
        self.depth = depth

    @property
    def name(self) -> str:
        return f"minimax(d{self.depth})"


class AlphaBetaAgent(_SearchAgent):
    """αβ探索 + 反復深化 + 置換表 + 手の並べ替え + 静止探索。"""

    kind = "alphabeta"

    def __init__(self, depth: int = 4, time_limit: float | None = None, tt_size_log2: int = 20) -> None:
        super().__init__(SearchOptions(max_depth=depth, time_limit=time_limit or 0.0), tt_size_log2)
        self.depth = depth
        self.time_limit = time_limit

    @property
    def name(self) -> str:
        return f"alphabeta({self.time_limit:g}s)" if self.time_limit else f"alphabeta(d{self.depth})"


AGENTS: dict[str, Any] = {  # 種類の名前 → AI を作る関数（クラス）
    "random": RandomAgent,
    "greedy": GreedyAgent,
    "minimax": MinimaxAgent,
    "alphabeta": AlphaBetaAgent,
    "mcts": partial(PureMCTSAgent, game="kyoto"),
    "llm": partial(LLMAgent, game="kyoto"),  # 言語モデルに手を選ばせる  # ネットを使わない純粋な MCTS
    "alphazero": partial(AlphaZeroNetAgent, game="kyoto"),  # 強化学習で学習したネット（models/alphazero_kyoto.bin）
}

AGENT_SPECS: list[AgentSpec] = [
    AgentSpec("random", "ランダム", "指せる手からでたらめに選ぶ。いちばん弱い。"),
    AgentSpec("greedy", "1手読み", "1手先だけを見て、駒の損得などで手を選ぶ。"),
    AgentSpec("minimax", "Minimax", "決めた手数先まで、すべての手を読む。",
              [ParamSpec("depth", "読む深さ", "int", 2, 1, 3, 1)]),
    AgentSpec("alphabeta", "AlphaBeta", "むだな読みを省いて深く読む。探索AIでいちばん強い。",
              [ParamSpec("depth", "読む深さ", "int", 4, 1, 8, 1),
               ParamSpec("time_limit", "1手の時間（秒）", "float", 0.0, 0.0, 5.0, 0.1)]),
    AgentSpec("mcts", "純粋なMCTS（ネットなし）", "ネットを使わず、でたらめに終局まで指した勝率だけで手を選ぶ。学習が要らない。読む回数が多いほど強い。",
              [ParamSpec("simulations", "読む回数", "int", 1000, 10, 20000, 10),
               ParamSpec("playouts", "1局面のでたらめな対局の数", "int", 4, 1, 32, 1), SOLVER_PARAM]),
    AgentSpec("llm", "LLM（言語モデル）", "局面を文章で渡し、言語モデルに手と理由を答えさせる。強くはないが、理由を言葉で説明する。"
              "環境変数 DOBUTSU_LLM で ollama（無料・既定）か anthropic（自分のキー・有料）を選ぶ。",
              [ParamSpec("smart", "賢いモデルを使う（料金が上がる）", "bool", False),
               ParamSpec("max_calls", "1局で呼ぶ回数の上限", "int", 60, 1, 300, 1)]),
]

# 強化学習AI（学習したネットの重みファイルがあるときだけ）
if model_available("kyoto"):
    AGENT_SPECS.append(AgentSpec(
        "alphazero", "AlphaZero型（強化学習）",
        "自己対戦だけで学んだニューラルネットの直感で、決めた回数だけ先を読む。読む回数が多いほど強い。",
        [ParamSpec("simulations", "読む回数", "int", 200, 1, 1600, 1), SOLVER_PARAM]))


def create_agent(kind: str, **params: Any) -> Agent:
    try:
        cls = AGENTS[kind]
    except KeyError:
        raise ValueError(f"unknown agent '{kind}'. choose from: {', '.join(AGENTS)}") from None
    if kind == "alphabeta" and params.get("time_limit") == 0:
        params["time_limit"] = None
    return cls(**params)
