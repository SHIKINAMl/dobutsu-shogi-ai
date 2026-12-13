"""Windows のアプリ版を作る（PyInstaller）。

    uv run python packaging/windows/build.py            # dist/DobutsuShogiAI/ と dist/DobutsuShogiAI-windows.zip

前もって必要なもの:
- C++ コアのビルド（uv sync）と PyInstaller（uv sync --group app）
- 画面のビルド（web/frontend で npm run build → python/dobutsu/web/static/）
- 完全解析の表の圧縮版（uv run dobutsu-online-table → data/pages/）。なくても作れるが、Perfect などは使えない

できあがるフォルダ:
    DobutsuShogiAI/
        DobutsuShogiAI.exe      ダブルクリックで起動
        _internal/              Python と C++ のコア、画面のファイル
        data/pages/             完全解析の表（圧縮版、約137MB）
        models/                 学習した AI の重み
        LICENSE・LICENSE-DATA.md・はじめに.txt
"""

from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAME = "DobutsuShogiAI"

README = """動物将棋・京都将棋 AI（Windows 版）

使い方
  DobutsuShogiAI.exe をダブルクリックすると、黒い画面が開き、続けてブラウザに対局画面が開きます。
  終わるときは、黒い画面を閉じてください。
  インターネットにはつなぎません（画面はこのパソコンの中のサーバーから表示しています）。

フォルダの中身
  DobutsuShogiAI.exe   本体
  _internal/           本体が使うファイル
  data/pages/          完全解析の表（Perfect・手加減AI・解析で使う）
  models/              強化学習で学習した AI の重み

説明・ソースコード
  https://github.com/SHIKINAMl/dobutsu-shogi-ai

ライセンス
  プログラムは MIT ライセンス（LICENSE）、データは CC BY 4.0（LICENSE-DATA.md）です。
  同梱しているライブラリ（Python・FastAPI・uvicorn・numpy・React など）は、それぞれのライセンスに従います。
"""


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main() -> None:
    ap = argparse.ArgumentParser(description="Windows のアプリ版を作る")
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    ap.add_argument("--no-table", action="store_true", help="完全解析の表を入れない")
    ap.add_argument("--no-zip", action="store_true")
    args = ap.parse_args()

    static = ROOT / "python/dobutsu/web/static"
    if not (static / "index.html").exists():
        sys.exit("画面がビルドされていません（web/frontend で npm run build）")
    table = ROOT / "data/pages"
    if not args.no_table and not (table / "perfect_compact_meta.json").exists():
        sys.exit("完全解析の表の圧縮版がありません（uv run dobutsu-solve → uv run dobutsu-online-table、または --no-table）")
    spec = importlib.util.find_spec("dobutsu._core")
    if spec is None or spec.origin is None:
        sys.exit("C++ コアがビルドされていません（uv sync）")

    work = args.out / "build"
    sep = ";"  # Windows の --add-data の区切り
    run([
        sys.executable, "-m", "PyInstaller", str(ROOT / "packaging/windows/launcher.py"),
        "--name", NAME, "--onedir", "--console", "--noconfirm", "--clean",
        "--distpath", str(args.out), "--workpath", str(work), "--specpath", str(work),
        "--paths", str(ROOT / "python"),
        "--add-binary", f"{spec.origin}{sep}dobutsu",
        "--add-data", f"{static}{sep}dobutsu/web/static",
        "--collect-submodules", "uvicorn",
        "--collect-submodules", "dobutsu.agents",
        "--collect-submodules", "dobutsu.kyoto",
        "--collect-submodules", "dobutsu.web",
        "--exclude-module", "torch",
        "--exclude-module", "dobutsu.rl",
        "--exclude-module", "matplotlib",
        "--exclude-module", "tkinter",
        "--exclude-module", "pytest",
    ])

    app = args.out / NAME
    (app / "models").mkdir(exist_ok=True)
    for f in (ROOT / "models").glob("*.bin"):
        shutil.copy2(f, app / "models" / f.name)
    if not args.no_table:
        shutil.copytree(table, app / "data/pages", dirs_exist_ok=True)
    for f in ("LICENSE", "LICENSE-DATA.md"):
        shutil.copy2(ROOT / f, app / f)
    (app / "はじめに.txt").write_text(README, encoding="utf-8-sig")

    if not args.no_zip:
        z = shutil.make_archive(str(args.out / f"{NAME}-windows"), "zip", args.out, NAME)
        print(f"zip: {z} ({Path(z).stat().st_size / 1e6:.0f}MB)")
    print(f"done: {app}")


if __name__ == "__main__":
    main()
