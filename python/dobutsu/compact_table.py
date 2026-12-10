"""完全解析の表の「圧縮版」（ブラウザ版を GitHub Pages に置くための形）。

元の表（2.35GB）から何も失わずに、約1/16の大きさにする。4つの工夫を重ねている。

1. 勝ち1手の局面を外す
   ライオンを取れる・トライできる局面（全体の57%）は、ブラウザのエンジンが表を引かずに確実に判断できる。
2. 最善手を「順位」で持つ
   手の番号（0〜179）の代わりに、table_move_order()（1手読みで良さそうな順）での順位を持つ。
   最善手はたいてい上位にあるので、0 や 1 ばかりになってよく縮む。
3. キーは差だけを持ち、バイトの位置ごとに並べ替える
   並べたキーの隣どうしの差は小さく、上位のバイトはほとんど 0。差の「最下位バイトだけ」「2番目のバイトだけ」…
   と並べ替えると、同じような値が続いて圧縮がよく効く（結果の値も同じように2バイトを分ける）。
4. 区画ごとに deflate で圧縮する
   4,096局面ずつの区画に分けて別々に圧縮するので、1局面を引くには区画1つ（約2KB）だけ読めばよい。
   deflate はブラウザが標準で解凍できる（DecompressionStream）。

ファイル:
    perfect_compact.bin        圧縮した区画を並べたもの
    perfect_compact_index.bin  各区画の先頭のキー（uint64 × 区画数）、続けて各区画の開始位置（uint64 × (区画数+1)）
    perfect_compact_meta.json  局面数など

区画を解凍した中身（n 局面）:
    キーの差   uint64 を n 個、バイトの位置ごとに並べ替えたもの（8n バイト）。最初の差は 0（先頭のキーは索引にある）
    結果の値   uint16 を n 個、同じく並べ替えたもの（2n バイト）。値の意味は元の表と同じ
    最善手     table_move_order() での順位（n バイト）。255 は合法手なし

    uv run dobutsu-online-table                  # data/perfect.bin → data/pages/
"""

from __future__ import annotations

import bisect
import json
import struct
import zlib
from pathlib import Path

BLOCK_SIZE = 4096
FORMAT = "dobutsu-perfect-compact-1"
WIN_IN_1 = 0x8000 | 1


def encode_block(keys, values, ranks) -> bytes:
    """区画1つぶん（numpy の配列）を圧縮する。"""
    import numpy as np

    keys = np.asarray(keys, dtype="<u8")
    deltas = np.diff(keys, prepend=keys[:1]).astype("<u8")
    planes = (
        deltas.view(np.uint8).reshape(-1, 8).T.tobytes()
        + np.asarray(values, dtype="<u2").view(np.uint8).reshape(-1, 2).T.tobytes()
        + np.asarray(ranks, dtype=np.uint8).tobytes()
    )
    return zlib.compress(planes, 9)


def decode_block(data: bytes, first_key: int) -> tuple[list[int], list[int], bytes]:
    """encode_block の逆。(キー, 結果の値, 最善手の順位) を返す。"""
    raw = zlib.decompress(data)
    n = len(raw) // 11
    keys = []
    k = first_key
    for i in range(n):
        d = 0
        for b in range(8):
            d |= raw[b * n + i] << (8 * b)
        k += d
        keys.append(k)
    values = [raw[8 * n + i] | raw[9 * n + i] << 8 for i in range(n)]
    return keys, values, raw[10 * n:]


def convert_compact(src: Path, out_dir: Path, block_size: int = BLOCK_SIZE) -> dict:
    """元の表を圧縮版に変換する。最善手の計算に全コアで数分かかる。"""
    import numpy as np

    from . import PerfectTable

    table = PerfectTable.load(str(src))
    ranks = np.frombuffer(table.best_moves(as_rank=True), dtype=np.uint8)
    del table
    total = len(ranks)
    keys = np.fromfile(src, dtype="<u8", count=total, offset=16)
    values = np.fromfile(src, dtype="<u2", count=total, offset=16 + 8 * total)

    keep = values != WIN_IN_1
    keys, values, ranks = keys[keep], values[keep], ranks[keep]
    n = len(keys)

    out_dir.mkdir(parents=True, exist_ok=True)
    num_blocks = (n + block_size - 1) // block_size
    offsets = [0]
    with open(out_dir / "perfect_compact.bin", "wb") as f:
        for b in range(num_blocks):
            lo, hi = b * block_size, min(n, (b + 1) * block_size)
            data = encode_block(keys[lo:hi], values[lo:hi], ranks[lo:hi])
            f.write(data)
            offsets.append(offsets[-1] + len(data))
    with open(out_dir / "perfect_compact_index.bin", "wb") as f:
        f.write(keys[::block_size].astype("<u8").tobytes())
        f.write(np.asarray(offsets, dtype="<u8").tobytes())
    meta = {"format": FORMAT, "count": int(n), "total_count": int(total), "block_size": block_size,
            "num_blocks": int(num_blocks), "excluded": "win_in_1", "best": "rank_in_table_move_order"}
    (out_dir / "perfect_compact_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


class CompactTableReader:
    """圧縮版の表を、ブラウザと同じ手順（索引で区画を決め、その区画だけ読んで解凍）で引く。"""

    def __init__(self, out_dir: Path) -> None:
        self.dir = Path(out_dir)
        meta = json.loads((self.dir / "perfect_compact_meta.json").read_text(encoding="utf-8"))
        if meta["format"] != FORMAT:
            raise ValueError(f"unknown format: {meta['format']}")
        nb = meta["num_blocks"]
        raw = (self.dir / "perfect_compact_index.bin").read_bytes()
        self.first_keys = list(struct.unpack_from(f"<{nb}Q", raw, 0))
        self.offsets = list(struct.unpack_from(f"<{nb + 1}Q", raw, 8 * nb))

    def lookup(self, key: int) -> tuple[int, int] | None:
        """(結果の値, 最善手の順位) を返す。表にない局面（勝ち1手の局面を含む）は None。"""
        b = bisect.bisect_right(self.first_keys, key) - 1
        if b < 0:
            return None
        with open(self.dir / "perfect_compact.bin", "rb") as f:
            f.seek(self.offsets[b])
            data = f.read(self.offsets[b + 1] - self.offsets[b])
        keys, values, ranks = decode_block(data, self.first_keys[b])
        i = bisect.bisect_left(keys, key)
        if i < len(keys) and keys[i] == key:
            return values[i], ranks[i]
        return None
