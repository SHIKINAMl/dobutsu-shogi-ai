"""AI（共通インターフェース）と対戦スクリプトのテスト。"""

import random

import pytest

dobutsu = pytest.importorskip("dobutsu")

from dobutsu import MATE, Game, Position, Searcher, SearchOptions, Status  # noqa: E402
from dobutsu.agents import AGENTS, NEEDS_PERFECT_TABLE, create_agent  # noqa: E402
from dobutsu.arena import parse_agent_spec, play_game, run_match  # noqa: E402

FAST_PARAMS = {"minimax": {"depth": 2}, "alphabeta": {"depth": 3}, "alphazero": {"simulations": 16}, "alphago": {"simulations": 16}}


@pytest.mark.parametrize("kind", [k for k in AGENTS if k not in NEEDS_PERFECT_TABLE | {"llm"}])  # 表が要るAIは test_perfect.py、LLM は test_llm_agent.py で
def test_agents_return_legal_moves(kind):
    agent = create_agent(kind, **FAST_PARAMS.get(kind, {}))
    rng = random.Random(0)
    for _ in range(20):
        game = Game()
        for _ in range(rng.randint(0, 10)):
            if game.is_over:
                break
            game.play(rng.choice(game.position.legal_moves()))
        if game.is_over:
            continue
        mv = agent.select_move(game)
        assert game.position.is_legal(mv)


@pytest.mark.parametrize("kind", ["greedy", "minimax", "alphabeta"])
def test_agents_take_the_win(kind):
    # ライオンを取れる局面では取る
    game = Game(Position.from_string("1l1/1G1/3/1L1 b -"))
    assert str(create_agent(kind, **FAST_PARAMS.get(kind, {})).select_move(game)) == "B2B1"


def test_alphabeta_reports_search_info():
    agent = create_agent("alphabeta", depth=5)
    agent.select_move(Game())
    info = agent.last_info
    assert info.depth == 5 and info.nodes > 0 and info.pv


def test_alphabeta_avoids_repetition_loss():
    game = Game()
    for mv in ["C4C3", "A1A2", "C3C4", "A2A1", "C4C3", "A1A2", "C3C4"]:
        game.play(mv)
    agent = create_agent("alphabeta", depth=4)
    assert str(agent.select_move(game)) != "A2A1"
    scores = {str(r.move): r.score for r in Searcher(16).analyze_game(game, 3)}
    assert scores["A2A1"] == -(MATE - 1)


def test_minimax_and_alphabeta_agree():
    p = Position.from_string("g1e/1l1/1C1/ELG w C")
    s = Searcher(16)
    mm = s.search(p, [], SearchOptions(max_depth=4, alphabeta=False))
    s.clear()
    ab = s.search(p, [], SearchOptions(max_depth=4, use_tt=False, use_quiescence=False))
    assert mm.score == ab.score
    assert ab.nodes < mm.nodes


def test_play_game_and_match():
    rec = play_game(create_agent("random", seed=1), create_agent("random", seed=2))
    assert rec.result != Status.ONGOING or rec.plies == 400
    match = run_match(parse_agent_spec("alphabeta:depth=3"), parse_agent_spec("random:seed=3"), 10, seed=1)
    assert match.games == 10
    assert match.a_wins >= 9  # 3手読みでもランダムにはほぼ負けない


def test_parse_agent_spec():
    agent = parse_agent_spec("alphabeta:depth=4,time_limit=0.1,use_tt=false")()
    assert agent.depth == 4 and agent.time_limit == 0.1 and agent.options.use_tt is False
