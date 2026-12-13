"""圧縮版の表（compact_table.py）を、元の表（PerfectTable）と同じ使い方で引く。

Windows のアプリ版など、元の表（2.35GB）を持たない環境で Perfect・手加減AI・解析に使う。
（compact_table.py はブラウザ版の表の作り方そのもので、変えると GitHub Actions が表を作り直すので、別のファイルにしている）
"""

from __future__ import annotations

import bisect
import zlib
from pathlib import Path

from .compact_table import CompactTableReader, decode_block


class _Value:
    """PerfectValue と同じ形（outcome, distance）。"""

    __slots__ = ("outcome", "distance")

    def __init__(self, outcome, distance: int) -> None:
        self.outcome = outcome
        self.distance = distance

    def __repr__(self) -> str:
        return f"PerfectValue({self.outcome.name}, {self.distance})"


class _MoveValue:
    """MoveValue と同じ形（move, value）。"""

    __slots__ = ("move", "value")

    def __init__(self, move, value: _Value) -> None:
        self.move = move
        self.value = value

    def __repr__(self) -> str:
        return f"MoveValue({self.move}, {self.value.outcome.name}, {self.value.distance})"


class CompactPerfectTable:
    """圧縮版の表を、元の表（PerfectTable）と同じ probe / move_values で引く。

    Windows のアプリ版など、元の表（2.35GB）を持たない環境で Perfect・手加減AI・解析に使う。
    ファイルは開いたままにして、区画を読むたびにその区画だけ解凍する（解凍した区画は覚えておく）。
    表から外した「勝ち1手の局面」は、ブラウザ版と同じくルールエンジンで確かめて答える。
    """

    MAX_BLOCKS = 4096  # 覚えておく区画の数（解凍後で約180MB まで）

    def __init__(self, out_dir: Path) -> None:
        import threading
        from collections import OrderedDict

        self._reader = CompactTableReader(out_dir)
        self._file = open(self._reader.dir / "perfect_compact.bin", "rb")
        self._blocks: OrderedDict[int, tuple[list[int], list[int]]] = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def load(path: str) -> "CompactPerfectTable":
        return CompactPerfectTable(Path(path))

    def _block(self, b: int) -> tuple[list[int], list[int]]:
        with self._lock:
            hit = self._blocks.get(b)
            if hit is not None:
                self._blocks.move_to_end(b)
                return hit
            r = self._reader
            self._file.seek(r.offsets[b])
            data = self._file.read(r.offsets[b + 1] - r.offsets[b])
        keys, values, _ = _decode_fast(data, self._reader.first_keys[b])
        with self._lock:
            self._blocks[b] = (keys, values)
            if len(self._blocks) > self.MAX_BLOCKS:
                self._blocks.popitem(last=False)
        return keys, values

    def _raw(self, key: int) -> int | None:
        b = bisect.bisect_right(self._reader.first_keys, key) - 1
        if b < 0:
            return None
        keys, values = self._block(b)
        i = bisect.bisect_left(keys, key)
        if i < len(keys) and keys[i] == key:
            return values[i]
        return None

    def probe(self, pos):
        from ._core import PerfectValue, Status

        O = PerfectValue.Outcome
        status = pos.status
        if status != Status.ONGOING:
            mine = Status.SENTE_WIN if pos.side_to_move == _sente() else Status.GOTE_WIN
            return _Value(O.WIN if status == mine else O.LOSS, 0)
        v = self._raw(pos.canonical_key())
        if v is None:
            # 勝ち1手の局面は表から外してある。指して勝ちになる手があればそれ
            if _wins_now(pos):
                return _Value(O.WIN, 1)
            return _Value(O.NOT_IN_TABLE, 0)
        if v == 0:
            return _Value(O.UNKNOWN, 0)
        return _Value(O.WIN if v & 0x8000 else O.LOSS, v & 0x7FFF)

    def move_values(self, pos):
        from ._core import PerfectValue

        O = PerfectValue.Outcome
        out = []
        for m in pos.legal_moves():
            c = self.probe(pos.after(m))
            if c.outcome == O.WIN:
                v = _Value(O.LOSS, c.distance + 1)
            elif c.outcome == O.LOSS:
                v = _Value(O.WIN, c.distance + 1)
            else:
                v = c
            out.append(_MoveValue(m, v))
        return out


def _sente():
    from ._core import Color

    return Color.SENTE


def _wins_now(pos) -> bool:
    """手番側に、指せばすぐ勝ちになる手（ライオンを取る・トライ）があるか。"""
    from ._core import Status

    mine = Status.SENTE_WIN if pos.side_to_move == _sente() else Status.GOTE_WIN
    return any(pos.after(m).status == mine for m in pos.legal_moves())


def _decode_fast(data: bytes, first_key: int) -> tuple[list[int], list[int], bytes]:
    """decode_block と同じ結果。numpy があれば numpy で速く解凍する。"""
    try:
        import numpy as np
    except ImportError:
        return decode_block(data, first_key)
    raw = np.frombuffer(zlib.decompress(data), dtype=np.uint8)
    n = len(raw) // 11
    deltas = raw[: 8 * n].reshape(8, n).T.copy().view("<u8").ravel()
    keys = (np.cumsum(deltas, dtype=np.uint64) + np.uint64(first_key)).tolist()
    values = raw[8 * n: 10 * n].reshape(2, n).T.copy().view("<u2").ravel().tolist()
    return keys, values, raw[10 * n:].tobytes()
