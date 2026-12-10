"""完全解析（小さな開始局面で作った表）と Perfect AI のテスト。"""

import pytest

dobutsu = pytest.importorskip("dobutsu")

from dobutsu import Game, PerfectTable, PerfectValue, Position, Status, _core, win_for  # noqa: E402
from dobutsu.agents import PerfectAgent, create_agent  # noqa: E402
from dobutsu.arena import play_game  # noqa: E402
from dobutsu.perfect import best_moves, describe  # noqa: E402

SMALL_START = "1l1/1c1/1C1/1L1 b -"
Outcome = PerfectValue.Outcome


@pytest.fixture(scope="module")
def small_table(tmp_path_factory):
    table, stats = _core.solve(Position.from_string(SMALL_START), 22, False)
    path = tmp_path_factory.mktemp("perfect") / "small.bin"
    table.save(str(path))
    return path, stats


def test_solve_stats(small_table):
    _, st = small_table
    assert st.positions == st.wins + st.losses + st.unknown
    assert st.start_value.outcome == Outcome.WIN  # この局面は先手の勝ち


def test_load_and_probe(small_table):
    path, st = small_table
    table = PerfectTable.load(str(path))
    assert len(table) == st.positions
    v = table.probe(Position.from_string(SMALL_START))
    assert (v.outcome, v.distance) == (st.start_value.outcome, st.start_value.distance)
    # 表にない局面
    assert table.probe(Position.initial()).outcome == Outcome.NOT_IN_TABLE
    assert "勝ち" in describe(v)


def test_perfect_agent_wins_in_announced_plies(small_table):
    """表が「n手で勝ち」と言う局面から、Perfect 同士で指すとちょうど n 手で勝つ。"""
    path, st = small_table
    a = PerfectAgent(table_path=path, seed=0)
    rec = play_game(a, PerfectAgent(table_path=path, seed=1), start=Position.from_string(SMALL_START))
    assert rec.result == Status.SENTE_WIN
    assert rec.plies == st.start_value.distance


def test_perfect_beats_alphabeta_from_won_position(small_table):
    path, _ = small_table
    for seed in range(3):
        rec = play_game(PerfectAgent(table_path=path, seed=seed), create_agent("alphabeta", depth=6),
                        start=Position.from_string(SMALL_START))
        assert rec.result == Status.SENTE_WIN


def test_best_moves_keep_the_win(small_table):
    path, _ = small_table
    table = PerfectTable.load(str(path))
    game = Game(Position.from_string(SMALL_START))
    me = game.position.side_to_move
    for mv in best_moves(table, game):
        child = table.probe(game.position.after(mv))
        assert child.outcome == Outcome.LOSS  # 相手（子局面の手番）の負け
    game.play(best_moves(table, game)[0])
    assert not game.is_over or game.result == win_for(me)


def test_teacher_agent(small_table):
    from dobutsu.agents import TeacherAgent

    path, st = small_table
    # accuracy=1 なら Perfect と同じく、表の手数どおりに勝つ
    rec = play_game(TeacherAgent(accuracy=1.0, table_path=path, seed=0), PerfectAgent(table_path=path, seed=1),
                    start=Position.from_string(SMALL_START))
    assert rec.result == Status.SENTE_WIN and rec.plies == st.start_value.distance
    with pytest.raises(ValueError):
        TeacherAgent(accuracy=1.5, table_path=path)
    # accuracy=0 でも合法手を返す
    weak = TeacherAgent(accuracy=0.0, table_path=path, seed=2)
    g = Game(Position.from_string(SMALL_START))
    assert weak.select_move(g) in g.position.legal_moves()


def test_save_load_non_ascii_path(small_table, tmp_path):
    """日本語を含むパスにも保存・読み込みできる。"""
    path, st = small_table
    table = PerfectTable.load(str(path))
    p = tmp_path / "完全解析" / "表.bin"
    p.parent.mkdir()
    table.save(str(p))
    assert len(PerfectTable.load(str(p))) == st.positions
