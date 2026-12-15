"""純粋な MCTS（ネットなし。core/include/rl/pure_mcts.hpp）のテスト。"""

import pytest

from dobutsu import Game
from dobutsu import kyoto as ky
from dobutsu.agents import create_agent
from dobutsu.kyoto.agents import create_agent as kyoto_agent

MAKERS = {"dobutsu": (Game, create_agent), "kyoto": (ky.Game, kyoto_agent)}


@pytest.mark.parametrize("game", ["dobutsu", "kyoto"])
def test_pure_mcts_plays_legal_moves_to_the_end(game):
    """両方のゲームで、終局まで合法手を指せる。"""
    cls, make = MAKERS[game]
    g = cls()
    a = make("mcts", simulations=50, playouts=1)
    for _ in range(40):
        if g.is_over:
            break
        m = a.select_move(g)
        assert m in g.position.legal_moves()
        g.play(m)


def test_pure_mcts_takes_the_lion():
    """1手で勝てる局面では、その手を指す（MCTS-Solver が終局の手をすぐ確定させる）。"""
    import random

    r = random.Random(3)
    a = create_agent("mcts", simulations=30, playouts=1)
    found = 0
    for _ in range(200):
        g = Game()
        for _ in range(r.randint(2, 20)):
            if g.is_over:
                break
            g.play(r.choice(g.position.legal_moves()))
        if g.is_over:
            continue
        wins = [m for m in g.position.legal_moves() if _wins(g, m)]
        if not wins:
            continue
        found += 1
        assert a.select_move(g) in wins
        assert a.last_info.win_in == 1
    assert found >= 3


def _wins(g, m):
    mover = g.position.side_to_move
    g.play(m)
    ok = g.is_over and g.position.status.name == ("SENTE_WIN" if mover.name == "SENTE" else "GOTE_WIN")
    g.undo()
    return ok
