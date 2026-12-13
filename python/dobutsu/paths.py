"""ファイルの置き場所。

ふだん（リポジトリから動かすとき）はリポジトリの直下、Windows のアプリ版（PyInstaller でまとめたもの）では
実行ファイルと同じフォルダを基準にする。どちらも、その下の data/（完全解析の表）と models/（学習した重み）を使う。
"""

from __future__ import annotations

import sys
from pathlib import Path


def is_app() -> bool:
    """Windows のアプリ版（PyInstaller でまとめたもの）として動いているか。"""
    return bool(getattr(sys, "frozen", False))


def base_dir() -> Path:
    if is_app():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    """完全解析の表などの置き場所。"""
    return base_dir() / "data"


def models_dir() -> Path:
    """学習した AI の重み（alphazero_<game>.bin）の置き場所。"""
    return base_dir() / "models"
