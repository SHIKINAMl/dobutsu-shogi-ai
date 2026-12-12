"""AlphaZero型の学習曲線の図（docs/img/alphazero_curve.svg）を作る。

    uv run python tools/plot_alphazero.py runs/alphazero/dobutsu_v1/metrics.csv
    uv run python tools/plot_alphazero.py runs/alphazero/kyoto_v1/metrics.csv --out docs/img/alphazero_kyoto_curve.svg

動物将棋：上は完全解析との一致（方策だけ・MCTS 128回）と価値の符号の正しさ、下は自己対戦での後手の勝率。
京都将棋（完全解析との一致の列がないとき）：上は探索AIとの対局の得点、下は自己対戦での先手の勝率。
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONT = "'Hiragino Sans','Yu Gothic UI','Yu Gothic','Meiryo','Noto Sans JP',sans-serif"
INK = "#1f2937"
MUTED = "#6b7280"
GRID = "#e5e7eb"
# 分類用の色（固定の順番：青・橙・緑青）
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"

W, LEFT, RIGHT = 760, 56, 190
PW = W - LEFT - RIGHT


def read(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def panel(top: int, height: int, title: str, xmax: int, series: list[dict]) -> list[str]:
    """0〜100% の縦軸を持つ1つの図。series は {label, color, pts, dash, marker}。"""
    def X(i: float) -> float:
        return LEFT + PW * (i - 1) / (xmax - 1)

    def Y(v: float) -> float:
        return top + height * (1 - v)

    out = [f'<text x="{LEFT}" y="{top - 14}" font-size="14" font-weight="bold">{title}</text>']
    for v in (0, 0.25, 0.5, 0.75, 1.0):
        out.append(f'<line x1="{LEFT}" y1="{Y(v):.1f}" x2="{LEFT + PW}" y2="{Y(v):.1f}" stroke="{GRID}"/>')
        out.append(f'<text x="{LEFT - 8}" y="{Y(v) + 4:.1f}" font-size="12" fill="{MUTED}" '
                   f'text-anchor="end">{int(v * 100)}%</text>')
    step = next(s for s in (10, 20, 50, 100, 200, 500, 1000) if xmax / s <= 10)
    for i in range(step, xmax + 1, step):
        out.append(f'<text x="{X(i):.1f}" y="{top + height + 18}" font-size="12" fill="{MUTED}" '
                   f'text-anchor="middle">{i}</text>')
    ends = []
    for s in series:
        d = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in s["pts"])
        dash = ' stroke-dasharray="6 4"' if s.get("dash") else ""
        out.append(f'<polyline points="{d}" fill="none" stroke="{s["color"]}" stroke-width="2" '
                   f'stroke-linejoin="round"{dash}/>')
        if s.get("marker"):
            for i, v in s["pts"]:
                out.append(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="4" fill="{s["color"]}" '
                           f'stroke="#ffffff" stroke-width="2"/>')
        i, v = s["pts"][-1]
        ends.append([Y(v), s, v])
    # 線の端のラベル（重ならないように 30px ずつ離す）
    ends.sort(key=lambda e: e[0])
    for k in range(1, len(ends)):
        ends[k][0] = max(ends[k][0], ends[k - 1][0] + 30)
    for y, s, v in ends:
        x = LEFT + PW + 12
        dash = ' stroke-dasharray="4 3"' if s.get("dash") else ""
        out.append(f'<line x1="{x}" y1="{y - 4:.1f}" x2="{x + 14}" y2="{y - 4:.1f}" stroke="{s["color"]}" '
                   f'stroke-width="3"{dash}/>')
        out.append(f'<text x="{x + 20}" y="{y:.1f}" font-size="12">{s["label"]}</text>')
        out.append(f'<text x="{x + 20}" y="{y + 14:.1f}" font-size="12" fill="{MUTED}">最後 {v:.1%}</text>')
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("metrics", type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "img" / "alphazero_curve.svg")
    ap.add_argument("--match-title", default="AlphaBeta（深さ4）との対局の得点（10反復ごとに20局、勝ち1・引き分け0.5）")
    args = ap.parse_args()

    rows = read(args.metrics)
    xmax = int(rows[-1]["iteration"])

    def pts(key: str, scale: float = 1.0) -> list[tuple[int, float]]:
        return [(int(r["iteration"]), float(r[key]) / scale) for r in rows if r.get(key)]

    def win_rate(key: str) -> list[tuple[int, float]]:
        return [(int(r["iteration"]), int(r[key]) / (int(r["sente_win"]) + int(r["gote_win"]) + int(r["draw"])))
                for r in rows]

    body = []
    if not any(r.get("policy_best") for r in rows):
        # 正解のないゲーム：探索AIとの対局の得点（勝ち1・引き分け0.5）
        body += panel(44, 260, args.match_title, xmax, [
            {"label": "得点", "color": ORANGE, "pts": pts("match_score"), "marker": True},
        ])
        body += panel(372, 120, "自己対戦での先手の勝率", xmax, [
            {"label": "先手の勝率", "color": BLUE, "pts": win_rate("sente_win")},
        ])
        return write(args.out, body)
    games = win_rate("gote_win")
    body += panel(44, 260, "完全解析との一致（方策・価値は2,000局面、MCTSは500局面）", xmax, [
        {"label": "MCTS 128回：最善手", "color": ORANGE, "pts": pts("mcts128_best"), "marker": True},
        {"label": "方策だけ：最善手", "color": BLUE, "pts": pts("policy_best")},
        {"label": "価値の符号", "color": AQUA, "pts": pts("value_sign"), "dash": True},
    ])
    body += panel(372, 120, "自己対戦での後手の勝率", xmax, [
        {"label": "後手の勝率", "color": BLUE, "pts": games},
    ])
    write(args.out, body)


def write(out: Path, body: list[str]) -> None:
    body.append(f'<text x="{LEFT + PW / 2}" y="{372 + 120 + 40}" font-size="12" fill="{MUTED}" '
                f'text-anchor="middle">反復（1反復＝自己対戦 512局 ＋ 学習）</text>')
    h = 372 + 120 + 52
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" viewBox="0 0 {W} {h}" '
           f'font-family="{FONT}" font-size="14" fill="{INK}">\n<rect width="{W}" height="{h}" fill="#ffffff"/>\n'
           + "\n".join(body) + "\n</svg>\n")
    out.write_text(svg, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
