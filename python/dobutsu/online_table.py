"""完全解析の表を、ブラウザ版（GitHub Pages）用の圧縮版に変換するコマンド。

    uv run dobutsu-online-table     # data/perfect.bin → data/pages/

圧縮版の形式と作り方は compact_table.py にある。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .perfect import default_table_path


def main() -> None:
    ap = argparse.ArgumentParser(description="完全解析の表を、ブラウザ版用の圧縮版に変換する")
    ap.add_argument("--src", type=Path, default=default_table_path())
    ap.add_argument("--out", type=Path, default=None, help="出力先（省略時 data/pages）")
    args = ap.parse_args()
    from .compact_table import convert_compact

    out = args.out or default_table_path().parent / "pages"
    meta = convert_compact(args.src, out)
    print(json.dumps(meta, ensure_ascii=False))
    for p in sorted(out.iterdir()):
        print(f"  {p.name}: {p.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()