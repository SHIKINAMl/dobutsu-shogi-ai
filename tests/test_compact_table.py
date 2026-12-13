"""ブラウザ版（GitHub Pages）用の圧縮版の表のテスト。"""

import random
import struct

import pytest

pytest.importorskip("numpy")

from dobutsu import PerfectTable, Position, _core  # noqa: E402

SMALL_START = "1l1/1c1/1C1/1L1 b -"


@pytest.fixture(scope="module")
def small_compact(tmp_path_factory):
    from dobutsu.compact_table import convert_compact

    d = tmp_path_factory.mktemp("compact")
    table, _ = _core.solve(Position.from_string(SMALL_START), 22, False)
    src = d / "small.bin"
    table.save(str(src))
    raw = src.read_bytes()
    (n,) = struct.unpack_from("<Q", raw, 8)
    keys = struct.unpack_from(f"<{n}Q", raw, 16)
    values = struct.unpack_from(f"<{n}H", raw, 16 + 8 * n)
    meta = convert_compact(src, d / "compact", block_size=64)
    return d / "compact", dict(zip(keys, values)), meta


def sample_keys(table: dict[int, int], k: int = 40) -> list[int]:
    rng = random.Random(0)
    present = rng.sample(sorted(table), k)
    absent = [0, 1, max(table) + 1] + [x + 1 for x in present[:5] if x + 1 not in table]
    return present + absent

def test_compact_values_match_original(small_compact):
    from dobutsu.compact_table import WIN_IN_1, CompactTableReader

    out, table, meta = small_compact
    assert meta["total_count"] == len(table)
    assert meta["count"] == sum(v != WIN_IN_1 for v in table.values())
    assert meta["num_blocks"] > 3
    r = CompactTableReader(out)
    for key in sample_keys(table, 200):
        got = r.lookup(key)
        want = table.get(key)
        if want is None or want == WIN_IN_1:
            assert got is None  # 勝ち1手の局面は外してある
        else:
            assert got is not None and got[0] == want


def test_compact_rank_is_a_best_move(small_compact):
    """保存した順位を table_move_order() で手に直すと、Python の Perfect が選ぶ最善手のどれかになる。"""
    from dobutsu import Game, table_move_order
    from dobutsu.compact_table import CompactTableReader
    from dobutsu.perfect import best_moves

    out, table, _ = small_compact
    r = CompactTableReader(out)
    probe_table = PerfectTable.load(str(out.parent / "small.bin"))
    rng = random.Random(2)
    checked = 0
    for _ in range(300):
        g = Game(Position.from_string(SMALL_START))
        for _ in range(rng.randrange(0, 14)):
            if g.is_over:
                break
            g.play(rng.choice(list(g.position.legal_moves())))
        if g.is_over:
            continue
        pos = g.position
        key = pos.canonical_key()
        got = r.lookup(key)
        if got is None:
            continue
        canon = Position.from_key(key)
        target = canon.after(table_move_order(canon)[got[1]]).canonical_key()
        real = {str(m) for m in pos.legal_moves() if pos.after(m).canonical_key() == target}
        assert real & {str(m) for m in best_moves(probe_table, Game(pos))}
        checked += 1
    assert checked >= 50


def test_compact_perfect_table_matches_original(small_compact):
    """圧縮版を元の表と同じ使い方（probe・move_values・最善手）で引くと、元の表と同じ答えになる。

    違ってよいのは、元の表にない局面（勝ち1手の局面の先は列挙していない）を、
    圧縮版が「1手で決着」と正しく答える場合だけ。
    """
    from dobutsu import Game, PerfectValue
    from dobutsu.compact_perfect import CompactPerfectTable
    from dobutsu.perfect import best_moves

    out, _, _ = small_compact
    O = PerfectValue.Outcome
    full = PerfectTable.load(str(out.parent / "small.bin"))
    comp = CompactPerfectTable(out)
    rng = random.Random(3)
    checked = 0
    for _ in range(300):
        g = Game(Position.from_string(SMALL_START))
        for _ in range(rng.randrange(0, 16)):
            if g.is_over:
                break
            g.play(rng.choice(list(g.position.legal_moves())))
        pos = g.position
        a, b = full.probe(pos), comp.probe(pos)
        if a.outcome == O.NOT_IN_TABLE:
            assert b.outcome in (O.NOT_IN_TABLE, O.WIN)
            continue
        assert (a.outcome, a.distance) == (b.outcome, b.distance)
        for x, y in zip(full.move_values(pos), comp.move_values(pos), strict=True):
            assert x.move == y.move
            if x.value.outcome == O.NOT_IN_TABLE:
                assert (y.value.outcome, y.value.distance) in ((O.NOT_IN_TABLE, 0), (O.LOSS, 2))
            else:
                assert (x.value.outcome, x.value.distance) == (y.value.outcome, y.value.distance)
        if not pos.is_terminal:
            assert {str(m) for m in best_moves(full, g)} == {str(m) for m in best_moves(comp, g)}
            checked += 1
    assert checked >= 50


def test_get_table_uses_compact_folder(small_compact, monkeypatch):
    """元の表がなく圧縮版だけあるときは、圧縮版を使う。"""
    from dobutsu import perfect
    from dobutsu.compact_perfect import CompactPerfectTable

    out, _, _ = small_compact
    monkeypatch.delenv("DOBUTSU_PERFECT_TABLE", raising=False)
    monkeypatch.setattr(perfect, "data_dir", lambda: out.parent / "nowhere")
    assert perfect.default_table_path().name == "perfect.bin"  # どちらもない
    monkeypatch.setattr(perfect, "data_dir", lambda: out.parent)
    (out.parent / "pages").mkdir(exist_ok=True)
    for f in out.iterdir():
        (out.parent / "pages" / f.name).write_bytes(f.read_bytes())
    assert perfect.default_table_path() == out.parent / "pages"  # small.bin は perfect.bin という名前ではない
    assert isinstance(perfect.get_table(perfect.default_table_path()), CompactPerfectTable)
