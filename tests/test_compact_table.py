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
