"""強さを測る道具（dobutsu.rl.gauntlet）のテスト。"""

from __future__ import annotations

import math
import time

import pytest

pytest.importorskip("numpy")

from dobutsu.rl import gauntlet  # noqa: E402


def test_openings_are_reproducible_and_legal():
    a = gauntlet.openings("kyoto", 10, plies=2, seed=7)
    b = gauntlet.openings("kyoto", 10, plies=2, seed=7)
    assert a == b and len(a) == 10
    assert gauntlet.openings("kyoto", 10, plies=2, seed=8) != a
    from dobutsu.rl.encoding import get_spec

    for moves in a:
        g = get_spec("kyoto").game_cls()
        for m in moves:
            gauntlet.play_str(g, m)
        assert not g.is_over


def test_fit_elo_recovers_score():
    # 甲が乙に 75% の得点 → 差は 400*log10(3) ≈ 191（引き分けを1局足すので少し縮む）
    games = [("x", "anchor", 1.0)] * 300 + [("x", "anchor", 0.0)] * 100
    elo = gauntlet.fit_elo(games, "anchor")
    assert elo["anchor"] == 0
    assert abs(elo["x"] - 400 * math.log10(3)) < 3


def test_fit_elo_chain_and_unbeaten():
    # a > b > anchor の鎖。全勝でも有限
    games = [("a", "b", 1.0)] * 30 + [("b", "anchor", 0.75)] * 40 + [("c", "anchor", 1.0)] * 10
    elo = gauntlet.fit_elo(games, "anchor")
    assert elo["a"] > elo["b"] > 0
    assert math.isfinite(elo["c"]) and elo["c"] > 0


def test_connected_to_drops_isolated_pairs():
    games = [("A", "anchor", 1.0), ("B", "A", 0.5), ("X", "Y", 1.0)]
    assert gauntlet.connected_to(games, "anchor") == {"anchor", "A", "B"}


def test_play_one_records_moves():
    t = gauntlet.Task("kyoto", "g1", "greedy", "random", 0, True, tuple(gauntlet.openings("kyoto", 1)[0]), 60)
    r = gauntlet.play_one(t)
    assert r["winner"] in ("a", "b", None)
    assert r["plies"] == len(r["opening"]) + len(r["moves"])
    assert {m[1] for m in r["moves"]} <= {"a", "b"}


def test_alphazero_time_limit():
    from dobutsu.agents.alphazero import AlphaZeroNetAgent, model_available
    from dobutsu.rl.encoding import get_spec

    if not model_available("kyoto"):
        pytest.skip("models/alphazero_kyoto.bin がない")
    ai = AlphaZeroNetAgent(1_000_000, game="kyoto", time_limit=0.1)
    g = get_spec("kyoto").game_cls()
    t0 = time.perf_counter()
    ai.select_move(g)
    sec = time.perf_counter() - t0
    assert 0.09 < sec < 0.5
    assert 1 < ai.last_info.nodes < 1_000_000
