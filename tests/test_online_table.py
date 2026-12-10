"""ブラウザ版用の区画形式の表と、それを引く GAS（gas/Code.gs）のテスト。"""

import bisect
import json
import random
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from dobutsu import PerfectTable, Position, _core  # noqa: E402
from dobutsu.online_table import BLOCK_SIZE, BlockTableReader, convert  # noqa: E402

SMALL_START = "1l1/1c1/1C1/1L1 b -"
HARNESS = Path(__file__).with_name("gas_harness.mjs")


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    d = tmp_path_factory.mktemp("online")
    table, _ = _core.solve(Position.from_string(SMALL_START), 22, False)
    src = d / "small.bin"
    table.save(str(src))
    raw = src.read_bytes()
    (n,) = struct.unpack_from("<Q", raw, 8)
    keys = struct.unpack_from(f"<{n}Q", raw, 16)
    values = struct.unpack_from(f"<{n}H", raw, 16 + 8 * n)
    meta = convert(src, d / "out")
    return d / "out", dict(zip(keys, values)), meta


def sample_keys(table: dict[int, int], k: int = 40) -> list[int]:
    rng = random.Random(0)
    present = rng.sample(sorted(table), k)
    absent = [0, 1, max(table) + 1] + [x + 1 for x in present[:5] if x + 1 not in table]
    return present + absent


def test_convert_layout(small):
    out, table, meta = small
    assert meta["count"] == len(table)
    assert meta["num_blocks"] == (len(table) + BLOCK_SIZE - 1) // BLOCK_SIZE
    assert (out / "perfect_blocks.bin").stat().st_size == len(table) * 10
    assert (out / "perfect_index.bin").stat().st_size == meta["num_blocks"] * 8


def test_block_reader_matches_original(small):
    out, table, _ = small
    r = BlockTableReader(out)
    for key in sample_keys(table):
        assert r.lookup(key) == table.get(key)


def test_values_agree_with_probe(small):
    """区画形式の値を元の表の probe と同じように読めば、同じ結果になる。"""
    out, table, _ = small
    r = BlockTableReader(out)
    probe_table = PerfectTable.load(str(out.parent / "small.bin"))
    pos = Position.from_string(SMALL_START)
    raw = r.lookup(pos.canonical_key())
    v = probe_table.probe(pos)
    assert raw is not None and bool(raw & 0x8000) == (v.outcome.name == "WIN") and (raw & 0x7FFF) == v.distance


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js がない")
def test_gas_code_matches_original(small):
    out, table, _ = small
    keys = sample_keys(table)
    proc = subprocess.run(
        ["node", str(HARNESS), str(out), ",".join(f"{k:016x}" for k in keys)],
        capture_output=True, text=True, check=True, encoding="utf-8",
    )
    res = json.loads(proc.stdout)
    assert res["result"]["values"] == [table.get(k) for k in keys]
    assert res["second"] == res["result"]
    assert res["cached"]  # 索引はキャッシュに入った
    # 区画は「使った区画の数」だけ読む（同じ区画のキーはまとめて1回）。doGet を2回呼んだので2倍
    idx = BlockTableReader(out).index
    blocks = {bisect.bisect_right(idx, k) - 1 for k in keys} - {-1}
    assert res["rangeReads"] == 2 * len(blocks) < 2 * len(keys)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js がない")
def test_gas_rejects_bad_input(small):
    out, _, _ = small
    proc = subprocess.run(["node", str(HARNESS), str(out), "zz"], capture_output=True, text=True, check=True,
                          encoding="utf-8")
    assert "error" in json.loads(proc.stdout)["result"]


# ---------- direct 形式（Hugging Face 用）----------

@pytest.fixture(scope="module")
def small_direct(small):
    from dobutsu.online_table import convert_direct

    out, table, _ = small
    meta = convert_direct(out.parent / "small.bin", out.parent / "direct")
    return out.parent / "direct", table, meta


def test_direct_values_match_original(small_direct):
    from dobutsu.online_table import DirectTableReader

    out, table, meta = small_direct
    assert (out / "perfect_direct.bin").stat().st_size == meta["count"] * 11
    r = DirectTableReader(out)
    for key in sample_keys(table):
        got = r.lookup(key)
        assert (got[0] if got else None) == table.get(key)


def test_direct_best_move_is_a_best_move(small_direct):
    """保存した最善手を実際の局面の手に直すと、Python の Perfect が選ぶ最善手のどれかになる。"""
    from dobutsu import Game, Move
    from dobutsu.online_table import DirectTableReader
    from dobutsu.perfect import best_moves

    out, table, _ = small_direct
    r = DirectTableReader(out)
    probe_table = PerfectTable.load(str(out.parent / "small.bin"))
    rng = random.Random(1)
    checked = 0
    for _ in range(200):  # 小さな開始局面からランダムに進めた局面で確かめる
        g = Game(Position.from_string(SMALL_START))
        for _ in range(rng.randrange(0, 12)):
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
        canon = Position.from_key(key)  # 正規化した向きの局面
        target = canon.after(Move.from_id(got[1])).canonical_key()
        real = [m for m in pos.legal_moves() if pos.after(m).canonical_key() == target]
        assert real, "保存した最善手が、実際の局面の合法手に対応しない"
        # 千日手を考えない（新しい対局の）最善手の集合と比べる
        fresh = Game(pos)
        best = {str(m) for m in best_moves(probe_table, fresh)}
        assert {str(m) for m in real} & best
        checked += 1
    assert checked >= 50


# ---------- compact 形式（GitHub Pages 用の圧縮版）----------

@pytest.fixture(scope="module")
def small_compact(small):
    from dobutsu.compact_table import convert_compact

    out, table, _ = small
    meta = convert_compact(out.parent / "small.bin", out.parent / "compact", block_size=64)
    return out.parent / "compact", table, meta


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
