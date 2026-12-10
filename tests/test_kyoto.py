"""京都将棋（C++コアの Python 版、AI、サーバー）のテスト。"""

import random

import pytest
from fastapi.testclient import TestClient

from dobutsu import Color, Status
from dobutsu.kyoto import EndReason, Face, Game, Move, Position, perft
from dobutsu.kyoto.agents import AGENT_SPECS, create_agent
from dobutsu.web.app import create_app

from reference_kyoto import Pos, perft as ref_perft


def test_initial_position():
    p = Position.initial()
    assert str(p) == "pgkst/5/5/5/TSKGP b -"
    assert p.side_to_move == Color.SENTE
    assert len(p.legal_moves()) == 12
    assert p.cell(24) == (Color.SENTE, Face.PAWN)
    assert not p.in_check


def test_perft_matches_reference():
    assert [perft(Position.initial(), d) for d in (1, 2, 3)] == [12, 137, 1636]


def test_random_positions_match_reference():
    """ランダムに進めた局面で、合法手の集合が参照実装と一致する。"""
    rng = random.Random(0)
    for _ in range(30):
        g = Game()
        for _ in range(rng.randrange(0, 30)):
            if g.is_over:
                break
            g.play(rng.choice(g.position.legal_moves()))
        pos = g.position
        ref = Pos.parse(str(pos))
        assert sorted(str(m) for m in pos.legal_moves()) == sorted(ref.legal_moves())
        assert perft(pos, 2) == ref_perft(ref, 2)


def test_flip_drop_and_mate():
    p = Position.initial().after("E5E4")
    assert p.cell(19) == (Color.SENTE, Face.ROOK)  # 歩が進むと飛
    mate = Position.from_string("k4/5/1T3/5/4K b G")
    after = mate.after("G*A2")
    assert after.in_check and after.status == Status.SENTE_WIN
    g = Game(mate)
    g.play("G*A2")
    assert g.is_over and g.end_reason == EndReason.CHECKMATE
    with pytest.raises(ValueError):
        Position.initial().after("C5C3")


@pytest.mark.parametrize("kind", ["random", "greedy", "minimax", "alphabeta"])
def test_agents_play_legal_moves(kind):
    params = {"minimax": {"depth": 1}, "alphabeta": {"depth": 2}}.get(kind, {})
    a = create_agent(kind, **params)
    g = Game()
    for _ in range(6):
        if g.is_over:
            break
        m = a.select_move(g)
        assert g.position.is_legal(m)
        g.play(m)


def test_alphabeta_finds_mate_and_beats_random():
    g = Game(Position.from_string("k4/5/1T3/5/4K b G"))
    m = create_agent("alphabeta", depth=3).select_move(g)
    assert g.position.after(m).status == Status.SENTE_WIN
    ab, rnd = create_agent("alphabeta", depth=3), create_agent("random", seed=1)
    g = Game()
    while not g.is_over and g.ply < 300:
        g.play((ab if g.ply % 2 == 0 else rnd).select_move(g))
    assert g.result == Status.SENTE_WIN


def test_server_kyoto_game():
    with TestClient(create_app(static_dir=None, perfect_path=None)) as c:
        kinds = [a["kind"] for a in c.get("/api/agents", params={"variant": "kyoto"}).json()]
        assert kinds == [s.kind for s in AGENT_SPECS]
        s = c.post("/api/games", json={"variant": "kyoto", "sente": {"type": "human"}, "gote": {"type": "human"}}).json()
        assert s["variant"] == "kyoto"
        assert len(s["position"]["board"]) == 5 and len(s["position"]["board"][0]) == 5
        assert s["position"]["hands"]["sente"] == {"P": 0, "T": 0, "S": 0, "G": 0}
        assert len(s["legal_moves"]) == 12
        s = c.post(f"/api/games/{s['id']}/moves", json={"move": "E5E4"}).json()
        assert s["position"]["board"][3][4] == {"piece": "R", "owner": "sente"}
        a = c.get(f"/api/games/{s['id']}/analysis", params={"depth": 2}).json()
        assert a["perfect_available"] is False and a["moves"] and any(m["best"] for m in a["moves"])
        assert c.get(f"/api/games/{s['id']}/review").json()["available"] is False
        # 京都将棋では完全解析のAIは選べない
        r = c.post("/api/games", json={"variant": "kyoto", "gote": {"type": "ai", "kind": "perfect"}})
        assert r.status_code == 400


def test_move_ids():
    assert Move.parse("R*C3").drop_face == Face.ROOK
    assert Move.from_id(Move.parse("C5C4").id) == Move.parse("C5C4")
