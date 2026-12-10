"""ブラウザ版のための「区画形式」の完全解析の表。

元の表（data/perfect.bin）は「並べたキー全部 → 結果全部」の形で、1局面を引くのに全体が要る。
ブラウザ版では表を Google ドライブに置き、GAS（gas/Code.gs）が必要な区画だけを範囲指定で読む。
そのために、次の3ファイルに作り直す。

    perfect_blocks.bin  区画を並べたもの。区画 i は先頭から i * BLOCK_SIZE * 10 バイト目にあり、
                        「キー（uint64, little endian）× n」のあとに「結果（uint16）× n」が続く。
                        n は BLOCK_SIZE（最後の区画だけ少ない）。
    perfect_index.bin   各区画の先頭のキー（uint64）を並べたもの。どの区画を読むかを決める索引。
    perfect_meta.json   局面数・区画の大きさなど。

結果の値は元の表と同じ: 0 = どちらも勝ちに持ち込めない、それ以外は (0x8000 なら勝ち) | 決着までの手数。

    uv run dobutsu-online-table                 # data/perfect.bin → data/online/
"""

from __future__ import annotations

import argparse
import bisect
import json
import struct
from pathlib import Path

from .perfect import default_table_path

BLOCK_SIZE = 4096
ENTRY_BYTES = 10  # キー 8 + 結果 2
FORMAT = "dobutsu-perfect-blocks-1"
MAGIC = b"DBTPERF1"


def convert(src: Path, out_dir: Path, block_size: int = BLOCK_SIZE) -> dict:
    """元の表を区画形式に変換する。メモリは表の大きさ（約2.4GB）ぶん使う。"""
    import numpy as np

    with open(src, "rb") as f:
        if f.read(8) != MAGIC:
            raise ValueError(f"not a perfect table: {src}")
        (n,) = struct.unpack("<Q", f.read(8))
    keys = np.fromfile(src, dtype="<u8", count=n, offset=16)
    values = np.fromfile(src, dtype="<u2", count=n, offset=16 + 8 * n)
    if len(keys) != n or len(values) != n:
        raise ValueError(f"truncated perfect table: {src}")

    out_dir.mkdir(parents=True, exist_ok=True)
    num_blocks = (n + block_size - 1) // block_size
    with open(out_dir / "perfect_blocks.bin", "wb") as f:
        for b in range(num_blocks):
            lo, hi = b * block_size, min(n, (b + 1) * block_size)
            f.write(keys[lo:hi].tobytes())
            f.write(values[lo:hi].tobytes())
    keys[::block_size].astype("<u8").tofile(out_dir / "perfect_index.bin")
    meta = {"format": FORMAT, "count": int(n), "block_size": block_size, "num_blocks": int(num_blocks)}
    (out_dir / "perfect_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


class BlockTableReader:
    """区画形式の表を、GAS と同じ手順（索引で区画を決めて、その区画だけ読む）で引く。テストと確認用。"""

    def __init__(self, out_dir: Path) -> None:
        self.dir = Path(out_dir)
        meta = json.loads((self.dir / "perfect_meta.json").read_text(encoding="utf-8"))
        if meta["format"] != FORMAT:
            raise ValueError(f"unknown format: {meta['format']}")
        self.count = meta["count"]
        self.block_size = meta["block_size"]
        raw = (self.dir / "perfect_index.bin").read_bytes()
        self.index = list(struct.unpack(f"<{len(raw) // 8}Q", raw))
        self.reads = 0  # 読んだ区画の数

    def lookup(self, key: int) -> int | None:
        """結果の値（uint16）を返す。表にない局面は None。"""
        b = bisect.bisect_right(self.index, key) - 1
        if b < 0:
            return None
        n = min(self.block_size, self.count - b * self.block_size)
        with open(self.dir / "perfect_blocks.bin", "rb") as f:
            f.seek(b * self.block_size * ENTRY_BYTES)
            data = f.read(n * ENTRY_BYTES)
        self.reads += 1
        keys = struct.unpack(f"<{n}Q", data[: 8 * n])
        i = bisect.bisect_left(keys, key)
        if i < n and keys[i] == key:
            return struct.unpack_from("<H", data, 8 * n + 2 * i)[0]
        return None


def main() -> None:
    ap = argparse.ArgumentParser(description="完全解析の表を、ブラウザ版（GAS）用の区画形式に変換する")
    ap.add_argument("--src", type=Path, default=default_table_path())
    ap.add_argument("--out", type=Path, default=default_table_path().parent / "online")
    args = ap.parse_args()
    meta = convert(args.src, args.out)
    sizes = {p.name: p.stat().st_size for p in sorted(args.out.iterdir())}
    print(json.dumps(meta, ensure_ascii=False))
    for name, size in sizes.items():
        print(f"  {name}: {size:,} bytes")


if __name__ == "__main__":
    main()
