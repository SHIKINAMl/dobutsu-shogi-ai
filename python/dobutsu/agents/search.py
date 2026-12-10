"""探索AI: Minimax と AlphaBeta（探索の本体は C++）。"""

from __future__ import annotations

from .. import EvalWeights, Game, Move, Searcher, SearchOptions
from .base import Agent, MoveInfo


class _SearchAgent(Agent):
    def __init__(self, options: SearchOptions, tt_size_log2: int = 20) -> None:
        super().__init__()
        self.options = options
        self.searcher = Searcher(tt_size_log2)

    def select_move(self, game: Game) -> Move:
        result = self.searcher.search_game(game, self.options)
        if result.best_move is None:
            raise ValueError("no legal move")
        self.last_info = MoveInfo(
            score=result.score,
            depth=result.depth,
            nodes=result.nodes,
            seconds=result.seconds,
            pv=[str(m) for m in result.pv],
        )
        return result.best_move

    def reset(self) -> None:
        self.searcher.clear()


class MinimaxAgent(_SearchAgent):
    """深さ depth まで、すべての手を読む（枝刈りなし）。AlphaBeta と比べるための素の全探索。"""

    kind = "minimax"

    def __init__(self, depth: int = 3) -> None:
        super().__init__(SearchOptions(max_depth=depth, alphabeta=False))
        self.depth = depth

    @property
    def name(self) -> str:
        return f"minimax(d{self.depth})"


class AlphaBetaAgent(_SearchAgent):
    """αβ探索 + 反復深化 + 置換表 + 手の並べ替え + 静止探索。

    depth と time_limit のどちらか（または両方）で強さを決める。
    time_limit を指定すると、その秒数で読めるところまで読む。
    """

    kind = "alphabeta"

    def __init__(
        self,
        depth: int = 8,
        time_limit: float | None = None,
        *,
        use_tt: bool = True,
        use_ordering: bool = True,
        use_quiescence: bool = True,
        weights: EvalWeights | None = None,
        tt_size_log2: int = 20,
    ) -> None:
        options = SearchOptions(
            max_depth=depth,
            time_limit=time_limit or 0.0,
            use_tt=use_tt,
            use_ordering=use_ordering,
            use_quiescence=use_quiescence,
            weights=weights or EvalWeights(),
        )
        super().__init__(options, tt_size_log2)
        self.depth = depth
        self.time_limit = time_limit

    @property
    def name(self) -> str:
        if self.time_limit:
            return f"alphabeta({self.time_limit:g}s)"
        return f"alphabeta(d{self.depth})"
