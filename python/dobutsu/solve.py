"""完全解析の表を作るコマンド。

    uv run dobutsu-solve                      # data/perfect.bin を作る
    uv run dobutsu-solve --out other.bin --log2 30
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from . import Position, _core
from .perfect import default_table_path


def main() -> None:
    ap = argparse.ArgumentParser(description="動物将棋の全局面を解く")
    ap.add_argument("--out", type=Path, default=default_table_path())
    ap.add_argument("--log2", type=int, default=29, help="作業用ハッシュ表の大きさ（2^log2 エントリ、1エントリ11バイト）")
    ap.add_argument("--start", default=None, help="開始局面の文字列（省略時は初期局面）")
    args = ap.parse_args()

    start = Position.from_string(args.start) if args.start else Position.initial()
    print(f"solving from {start} ...")
    t0 = time.perf_counter()
    table, st = _core.solve(start, args.log2, True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    table.save(str(args.out))
    print(f"positions: {st.positions:,} (win {st.wins:,} / loss {st.losses:,} / unknown {st.unknown:,})")
    print(f"start position: {st.start_value}")
    print(f"saved {args.out} in {time.perf_counter() - t0:.1f}s")


if __name__ == "__main__":
    main()
