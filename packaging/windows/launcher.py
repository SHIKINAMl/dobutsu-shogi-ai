"""Windows のアプリ版の入口（PyInstaller でまとめる）。

ダブルクリックすると、このパソコンの中でサーバーを立ち上げ、ブラウザで対局画面を開く。
黒い画面（コンソール）を閉じると終わる。--no-browser を付けると、ブラウザを開かない（動作の確かめ用）。
"""

from __future__ import annotations

import socket
import sys
import threading
import webbrowser


def free_port(preferred: int = 8000) -> int:
    """preferred が空いていればそれ、使われていれば空いている番号。"""
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return s.getsockname()[1]
    raise RuntimeError("空いているポートが見つかりません")


def main() -> None:
    import uvicorn

    from dobutsu.perfect import default_table_path, is_compact
    from dobutsu.web.app import create_app

    port = free_port()
    url = f"http://localhost:{port}"
    table = default_table_path()
    print("動物将棋・京都将棋 AI")
    print(f"  画面: {url}  （ブラウザが開かないときは、この住所を開いてください）")
    if table.exists():
        print(f"  完全解析の表: {table}{'（圧縮版）' if is_compact(table) else ''}")
    else:
        print("  完全解析の表が見つかりません。Perfect（完全解析）・手加減AI・解析は使えません")
    print("  終わるときは、この画面を閉じてください")
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        print(f"エラー: {e}")
        input("Enter キーで閉じます")
        sys.exit(1)
