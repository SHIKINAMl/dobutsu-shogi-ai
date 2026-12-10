"""C++コア（dobutsu）を、素朴なPython参照実装（reference_rules.py）と照らし合わせるテスト。"""

import random

import pytest

dobutsu = pytest.importorskip("dobutsu")

from reference_rules import INITIAL, Pos, perft as ref_perft  # noqa: E402

from dobutsu import EndReason, Game, Move, Position, Status  # noqa: E402


def ref_status(p: Pos) -> Status:
    w = p.winner()
    if w is None:
        return Status.ONGOING
    return Status.SENTE_WIN if w == 0 else Status.GOTE_WIN


def test_initial_position():
    p = Position.initial()
    assert str(p) == INITIAL
    assert sorted(str(m) for m in p.legal_moves()) == ["B3B2", "B4A3", "B4C3", "C4C3"]


@pytest.mark.parametrize("depth", range(1, 7))
def test_perft_matches_reference(depth):
    assert dobutsu.perft(Position.initial(), depth) == ref_perft(Pos.parse(INITIAL), depth)


def choose_move(pos: Position, rng: random.Random, smart: bool) -> str:
    """smart=True なら「ライオンを取れるなら取る・ライオンをただで取られる手は避ける」。
    完全なランダムだとすぐライオンを取られて終わり、打つ手や成りがあまり出てこないため。"""
    moves = pos.legal_moves()
    if smart:
        me = pos.side_to_move
        winning = [m for m in moves if pos.after(m).status != Status.ONGOING]
        if winning:
            return str(rng.choice(winning))
        safe = []
        for m in moves:
            nxt = pos.after(m)
            if not any(nxt.after(r).status != Status.ONGOING and nxt.after(r).lion_square(me) < 0
                       for r in nxt.legal_moves()):
                safe.append(m)
        if safe:
            moves = safe
    return str(rng.choice(moves))


def test_random_games_match_reference():
    """多数の対局で、毎手の合法手・局面・勝敗が参照実装と一致することを確かめる。"""
    rng = random.Random(20261210)
    seen = {"drop": 0, "promotion": 0, "try": 0, "catch": 0, "plies": 0}
    for game_index in range(1000):
        smart = game_index % 2 == 1
        core = Position.initial()
        ref = Pos.parse(INITIAL)
        for _ply in range(300):
            assert str(core) == ref.text()
            assert core.status == ref_status(ref)
            core_moves = sorted(str(m) for m in core.legal_moves())
            assert core_moves == ref.moves()
            if not core_moves:
                loser = 1 - ref.winner()
                seen["catch" if ref.find_lion(loser) is None else "try"] += 1
                break
            mv = choose_move(core, rng, smart)
            seen["drop"] += "*" in mv
            before_h = str(core).split()[0].upper().count("H")
            core = core.after(mv)
            ref = ref.play(mv)
            seen["promotion"] += str(core).split()[0].upper().count("H") > before_h
            seen["plies"] += 1
            # 局面の文字列から作り直しても同じ局面になる
            assert Position.from_string(str(core)) == core
    # 打つ手・成り・トライ・キャッチがどれも十分に出てきたこと（照合の範囲が偏っていないこと）
    assert all(seen[k] >= 50 for k in ("drop", "promotion", "try", "catch")), seen


def test_move_ids_cover_actions():
    ids = {m.id for m in Position.initial().legal_moves()}
    assert all(0 <= i < dobutsu.NUM_ACTIONS for i in ids)
    assert Move.from_id(Move.parse("C*B2").id) == Move.parse("C*B2")


def test_canonical_key_symmetry():
    rng = random.Random(1)
    p = Position.initial()
    for _ in range(50):
        moves = p.legal_moves()
        if not moves:
            break
        p = p.after(rng.choice(moves))
        assert p.canonical_key() == p.rotated().canonical_key() == p.mirrored().canonical_key()


def test_repetition_loses():
    g = Game()
    for _ in range(2):
        for mv in ["C4C3", "A1A2", "C3C4", "A2A1"]:
            assert not g.is_over
            g.play(mv)
    assert g.is_over
    assert g.result == Status.SENTE_WIN
    assert g.end_reason == EndReason.REPETITION


def test_illegal_move_raises():
    g = Game()
    with pytest.raises(ValueError):
        g.play("A4A3")  # ゾウはまっすぐ進めない
    with pytest.raises(ValueError):
        Position.from_string("not a position")
