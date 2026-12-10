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
