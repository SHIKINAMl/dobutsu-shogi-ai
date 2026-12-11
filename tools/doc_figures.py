"""ドキュメントの図（docs/img/*.svg）を作る。

    uv run python tools/doc_figures.py

局面キーの図は C++ コアから、区画・順位の図は圧縮版の表（data/pages/、`uv run dobutsu-online-table` で作る）から
実際の値を読んで描く。表がなければ、その図は飛ばす。
"""

from __future__ import annotations

import collections
import heapq
import json
import zlib
from pathlib import Path

import numpy as np

from dobutsu import Position

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "img"
PAGES = ROOT / "data" / "pages"
FONT = "'Hiragino Sans','Yu Gothic UI','Yu Gothic','Meiryo','Noto Sans JP',sans-serif"
MONO = "'Consolas','Menlo','DejaVu Sans Mono',monospace"

INK = "#1f2937"
MUTED = "#6b7280"
LINE = "#d1d5db"
SENTE = "#2563eb"
GOTE = "#dc2626"
C_BOARD = "#fde68a"
C_HAND = "#bbf7d0"
C_STM = "#e9d5ff"
C_KEY = "#bfdbfe"
C_VAL = "#fed7aa"
C_RANK = "#c7d2fe"
C_ZERO = "#f3f4f6"


def svg(w: int, h: int, body: list[str]) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'font-family="{FONT}" font-size="14" fill="{INK}">\n'
            f'<rect width="{w}" height="{h}" fill="#ffffff"/>\n' + "\n".join(body) + "\n</svg>\n")


def text(x, y, s, size=14, anchor="start", fill=INK, weight="normal", family=None) -> str:
    fam = f' font-family="{family}"' if family else ""
    return (f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" fill="{fill}" '
            f'font-weight="{weight}"{fam}>{s}</text>')


def rect(x, y, w, h, fill, stroke=LINE, rx=0) -> str:
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" rx="{rx}"/>'


def arrow(x1, y1, x2, y2, color=MUTED) -> str:
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="2" '
            f'marker-end="url(#ah)"/>')


DEFS = (f'<defs><marker id="ah" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
        f'<path d="M0,0 L8,4 L0,8 z" fill="{MUTED}"/></marker></defs>')


# ---------------- 局面キー ----------------

NAMES = {1: "ひ", 2: "き", 3: "ぞ", 4: "ラ", 5: "に"}  # 先手 1〜5、後手 6〜10（5を足す）


def key_layout() -> str:
    pos = Position.initial()
    key = pos.key()
    nib = [(key >> (4 * sq)) & 0xF for sq in range(12)]
    body = [DEFS]
    body.append(text(20, 30, "初期局面の局面キー（58ビット）", 18, weight="bold"))

    # 盤
    bx, by, cs = 40, 70, 62
    for i, c in enumerate("ABC"):
        body.append(text(bx + i * cs + cs / 2, by - 10, c, 13, "middle", MUTED))
    for r in range(4):
        body.append(text(bx - 14, by + r * cs + cs / 2 + 5, str(r + 1), 13, "middle", MUTED))
        for c in range(3):
            sq = r * 3 + c
            v = nib[sq]
            body.append(rect(bx + c * cs, by + r * cs, cs, cs, "#fffbeb", "#b45309"))
            if v:
                owner = SENTE if v <= 5 else GOTE
                body.append(text(bx + c * cs + cs / 2, by + r * cs + cs / 2 + 7, NAMES[(v - 1) % 5 + 1], 22,
                                 "middle", owner, "bold"))
            body.append(text(bx + c * cs + cs - 5, by + r * cs + 15, str(v), 12, "end", MUTED, family=MONO))
            body.append(text(bx + c * cs + 5, by + r * cs + cs - 6, f"{sq}", 10, "start", "#9ca3af", family=MONO))
    body.append(text(bx, by + 4 * cs + 22, "右上の数＝マスの値（4ビット）", 12, fill=MUTED))
    body.append(text(bx, by + 4 * cs + 40, "左下の数＝マスの番号（行×3＋列）", 12, fill=MUTED))

    # マスの値の表
    lx, ly = 280, 82
    body.append(text(lx, ly, "マスの値", 14, weight="bold"))
    rows = [("0", "空き", INK), ("1〜5", "先手の ひよこ・きりん・ぞう・ライオン・にわとり", SENTE),
            ("6〜10", "後手の ひよこ・きりん・ぞう・ライオン・にわとり", GOTE)]
    for i, (v, s, col) in enumerate(rows):
        body.append(text(lx, ly + 24 + i * 22, v, 13, family=MONO, fill=col, weight="bold"))
        body.append(text(lx + 56, ly + 24 + i * 22, s, 13))
    body.append(text(lx, ly + 100, "持ち駒：駒の種類ごとに（先手の枚数, 後手の枚数）の組を 0〜5 の番号で 3ビット", 13))
    body.append(text(lx, ly + 122, "手番：0＝先手、1＝後手", 13))

    # ビット列（上位から）
    segs = [("手番", 1, C_STM, "0"), ("ぞう", 3, C_HAND, "0"), ("きりん", 3, C_HAND, "0"), ("ひよこ", 3, C_HAND, "0")]
    names = [f"{'ABC'[sq % 3]}{sq // 3 + 1}" for sq in range(12)]
    for sq in reversed(range(12)):
        segs.append((names[sq], 4, C_BOARD, f"{nib[sq]:x}"))
    unit = 13
    x0, y0 = 30, 440
    total = sum(s[1] for s in segs)
    x = x0
    body.append(text(x0, y0 - 46, "ビットの並び（左が上位ビット、右が最下位ビット）", 14, weight="bold"))
    bit = total
    for name, bits, color, val in segs:
        w = bits * unit
        body.append(rect(x, y0, w, 34, color, "#9ca3af"))
        body.append(text(x + w / 2, y0 + 23, val, 15, "middle", family=MONO, weight="bold"))
        body.append(text(x + w / 2, y0 - 8, name, 11, "middle", MUTED))
        bit -= bits
        x += w
    # 区切りの説明
    def brace(xa, xb, label, color, dy=0, anchor="middle", lx=None):
        yb = y0 + 46
        return (f'<path d="M{xa},{yb} v8 H{xb} v-8" fill="none" stroke="{color}" stroke-width="2"/>'
                + text(lx if lx is not None else (xa + xb) / 2, yb + 28 + dy, label, 13, anchor, INK))
    xs = x0
    body.append(brace(xs, xs + unit, "手番 1ビット", "#7c3aed", dy=22, anchor="start", lx=xs))
    body.append(brace(xs + unit + 2, xs + 10 * unit - 2, "持ち駒 3×3＝9ビット", "#16a34a"))
    body.append(brace(xs + 10 * unit + 2, x - 2, "盤 12マス×4＝48ビット（A1 が最下位）", "#b45309"))
    body.append(text(x0, y0 + 130, f"16進で 0x{key:015x}　＝　ビット 57 が手番、48〜56 が持ち駒、0〜47 が盤", 14,
                     family=None))
    return svg(820, 600, body)


def hand_code_table() -> str:
    """持ち駒の組 (先手, 後手) → 3ビットの番号。"""
    code = {(0, 0): 0, (1, 0): 1, (2, 0): 2, (0, 1): 3, (1, 1): 4, (0, 2): 5}
    body = [text(20, 28, "持ち駒の詰め方（駒1種類ぶん）", 16, weight="bold")]
    ox, oy, cs = 110, 70, 58
    body.append(text(ox + 1.5 * cs, oy - 22, "先手の枚数", 13, "middle", SENTE))
    body.append(f'<text x="{ox - 52}" y="{oy + 1.5 * cs}" font-size="13" fill="{GOTE}" text-anchor="middle" '
                f'transform="rotate(-90 {ox - 52} {oy + 1.5 * cs})">後手の枚数</text>')
    for s in range(3):
        body.append(text(ox + s * cs + cs / 2, oy - 4, str(s), 13, "middle", MUTED))
    for g in range(3):
        body.append(text(ox - 12, oy + g * cs + cs / 2 + 5, str(g), 13, "middle", MUTED))
        for s in range(3):
            x, y = ox + s * cs, oy + g * cs
            if (s, g) in code:
                body.append(rect(x, y, cs, cs, C_HAND, "#16a34a"))
                body.append(text(x + cs / 2, y + cs / 2 + 7, str(code[(s, g)]), 20, "middle", weight="bold",
                                 family=MONO))
            else:
                body.append(rect(x, y, cs, cs, C_ZERO, LINE))
                body.append(text(x + cs / 2, y + cs / 2 + 5, "なし", 12, "middle", "#9ca3af"))
    tx = ox + 3 * cs + 30
    lines = ["同じ種類の駒は全部で2枚なので、",
             "先手と後手の枚数の合計は2以下。",
             "ありうる組は6通りだけなので、",
             "3ビット（0〜7）に入る。",
             "",
             "先手と後手を2ビットずつ持つと4ビット。",
             "3種類で3ビット節約できる。"]
    for i, s in enumerate(lines):
        body.append(text(tx, oy + 10 + i * 22, s, 13))
    return svg(620, 260, body)


# ---------------- 区画と圧縮 ----------------

def load_block(b: int | None = None):
    from dobutsu.compact_table import decode_block

    meta = json.loads((PAGES / "perfect_compact_meta.json").read_text())
    nb = meta["num_blocks"]
    ix = np.fromfile(PAGES / "perfect_compact_index.bin", dtype="<u8")
    first, offs = ix[:nb], ix[nb:]
    path = PAGES / "perfect_compact.bin"

    def read(i):
        with open(path, "rb") as f:
            f.seek(int(offs[i]))
            data = f.read(int(offs[i + 1] - offs[i]))
        return data, decode_block(data, int(first[i]))

    if b is None:
        return nb, read
    return read(b)


def block_planes() -> str:
    nb, read = load_block()
    data, (keys, vals, ranks) = read(nb // 2)
    k = np.array(keys, dtype="<u8")
    d = np.diff(k, prepend=k[:1]).astype("<u8")
    kp = d.view(np.uint8).reshape(-1, 8).T
    vp = np.array(vals, dtype="<u2").view(np.uint8).reshape(-1, 2).T
    rp = np.frombuffer(ranks, np.uint8)
    N = 16
    body = [DEFS, text(20, 30, "区画の中身：キーの差・結果・最善手を、バイトの位置ごとに並べる", 18, weight="bold")]

    # 上段：並べたキーと差
    y = 64
    body.append(text(20, y, "① キーを小さい順に並べ、隣との差をとる（区画の先頭6局面。実際の値）", 14, weight="bold"))
    hdr = ["局面キー（16進）", "前との差（10進）", "結果", "最善手の順位"]
    cx = [40, 260, 420, 560]
    for x, h in zip(cx, hdr):
        body.append(text(x, y + 26, h, 12, fill=MUTED))
    for i in range(6):
        yy = y + 48 + i * 22
        v = vals[i]
        res = "まだ決まらない" if v == 0 else (f"勝ち {v & 0x7fff}手" if v & 0x8000 else f"負け {v}手")
        body.append(text(cx[0], yy, f"0x{keys[i]:015x}", 13, family=MONO))
        body.append(text(cx[1], yy, "—（索引にある）" if i == 0 else f"{int(d[i]):,}", 13, family=MONO))
        body.append(text(cx[2], yy, res, 13))
        body.append(text(cx[3], yy, str(ranks[i]), 13, family=MONO))

    # 下段：バイトの面
    y2 = y + 200
    body.append(text(20, y2, f"② バイトの位置ごとに1列に並べる（区画の先頭{N}局面ぶん。灰色は 0 のバイト）", 14, weight="bold"))
    rows = [(f"差 {j}バイト目" + ("（最下位）" if j == 0 else ""), kp[j], C_KEY) for j in range(8)]
    rows += [("結果 下位", vp[0], C_VAL), ("結果 上位", vp[1], C_VAL), ("最善手の順位", rp, C_RANK)]
    cw, ch, lx = 38, 24, 190
    for r, (label, arr, col) in enumerate(rows):
        yy = y2 + 16 + r * ch
        body.append(text(lx - 10, yy + 17, label, 12, "end"))
        for i in range(N):
            v = int(arr[i])
            body.append(rect(lx + i * cw, yy, cw, ch, col if v else C_ZERO, "#ffffff"))
            body.append(text(lx + i * cw + cw / 2, yy + 17, f"{v:02x}" if r < 10 else str(v), 12, "middle",
                             INK if v else "#9ca3af", family=MONO))
        zeros = float((arr == 0).mean())
        body.append(text(lx + N * cw + 12, yy + 17, f"区画全体で 0 が {zeros:.0%}", 12, fill=MUTED))
    yb = y2 + 16 + len(rows) * ch + 26
    body.append(text(20, yb, f"③ 11列をこの順に1本につなげて deflate で圧縮する。"
                              f"この区画は 4,096局面 × 11バイト＝45,056バイト → {len(data):,}バイト", 14, weight="bold"))
    return svg(1000, yb + 22, body)


def size_steps() -> str:
    steps = [("元：キー8＋結果2＋最善手1バイトを固定長で", 2710), ("① 区画ごとに deflate", 266),
             ("② 勝ち1手の局面を外す", 166), ("③ 最善手を順位で持つ", 149), ("④ 最初の最善手を選ぶ（実測）", 137)]
    body = [text(20, 30, "表の大きさ（MB）：4つの工夫を重ねる", 18, weight="bold")]
    maxv, x0, w = 2710, 330, 560
    for i, (label, v) in enumerate(steps):
        y = 56 + i * 44
        body.append(text(x0 - 12, y + 21, label, 13, "end"))
        bw = max(3, w * v / maxv)
        body.append(rect(x0, y, bw, 30, "#3b82f6" if i == len(steps) - 1 else "#93c5fd", "none", 3))
        body.append(text(x0 + bw + 8, y + 21, f"{v:,} MB", 14, weight="bold" if i == len(steps) - 1 else "normal"))
    body.append(text(20, 56 + len(steps) * 44 + 14, "①〜③は区画を抜き出して測った見積もり。④は実際のファイルの大きさ。", 12,
                     fill=MUTED))
    return svg(980, 56 + len(steps) * 44 + 30, body)


def layout_compare(stats: dict) -> str:
    rows = [("固定長のまま（圧縮なし）", stats["fixed_raw"]), ("固定長のまま deflate", stats["fixed_deflate"]),
            ("キーを差にして deflate", stats["delta_fixed"]), ("差＋バイトの位置ごとに並べて deflate（採用）", stats["adopted"])]
    body = [text(20, 30, "同じ中身（勝ち1手を外した 1.07億局面）を、並べ方だけ変えて圧縮した大きさ（MB）", 17, weight="bold")]
    maxv, x0, w = rows[0][1], 390, 470
    for i, (label, v) in enumerate(rows):
        y = 56 + i * 44
        body.append(text(x0 - 12, y + 21, label, 13, "end"))
        bw = max(3, w * v / maxv)
        body.append(rect(x0, y, bw, 30, "#f97316" if i == len(rows) - 1 else "#fdba74", "none", 3))
        body.append(text(x0 + bw + 8, y + 21, f"{v:,.0f} MB", 14))
    body.append(text(20, 56 + len(rows) * 44 + 14, "区画を約300個抜き出して測り、全体に引き伸ばした見積もり（実際の採用版は 137MB）。", 12,
                     fill=MUTED))
    return svg(980, 56 + len(rows) * 44 + 30, body)


def huffman_lengths(freq: dict[int, int]) -> dict[int, int]:
    heap = [(f, i, [s]) for i, (s, f) in enumerate(freq.items())]
    heapq.heapify(heap)
    depth = collections.Counter()
    n = len(heap)
    while len(heap) > 1:
        f1, _, s1 = heapq.heappop(heap)
        f2, _, s2 = heapq.heappop(heap)
        for s in s1 + s2:
            depth[s] += 1
        n += 1
        heapq.heappush(heap, (f1 + f2, n, s1 + s2))
    return dict(depth)


def rank_huffman(hist: collections.Counter) -> str:
    total = sum(hist.values())
    shown = list(range(8))
    freq = {r: hist.get(r, 0) for r in shown}
    freq[8] = total - sum(freq.values())  # 8以上をまとめる
    lengths = huffman_lengths({k: v for k, v in freq.items() if v})
    body = [text(20, 30, "最善手の順位の出かた と、ハフマン符号の長さ", 18, weight="bold")]
    x0, base, bw, hmax = 70, 250, 74, 180
    for i, r in enumerate(list(freq)):
        p = freq[r] / total
        h = hmax * p / max(freq.values()) * total / total
        h = hmax * freq[r] / max(freq.values())
        x = x0 + i * (bw + 14)
        body.append(rect(x, base - h, bw, h, "#818cf8", "none", 3))
        body.append(text(x + bw / 2, base - h - 8, f"{p:.1%}", 13, "middle"))
        body.append(text(x + bw / 2, base + 20, "8以上" if r == 8 else str(r), 14, "middle", weight="bold"))
        body.append(text(x + bw / 2, base + 44, f"{lengths.get(r, 0)}ビット", 13, "middle", "#4338ca"))
    body.append(text(20, base + 20, "順位", 13, fill=MUTED))
    body.append(text(20, base + 44, "符号", 13, fill="#4338ca"))
    avg = sum(freq[r] * lengths.get(r, 0) for r in freq) / total
    body.append(text(20, base + 80, f"よく出る 0 には1ビット、まれな値には長い符号を割り当てる。平均 {avg:.2f}ビット／局面（そのままなら8ビット）", 14))
    body.append(text(20, base + 102, "deflate は、こうした符号を区画ごとに作り直して使う（実際の deflate の符号は、繰り返しの複写と組み合わせるので少し違う）。", 12,
                     fill=MUTED))
    return svg(900, base + 120, body)


def lz77_example() -> str:
    """0 が続く列が「複写」の指示数個に縮む様子。"""
    body = [DEFS, text(20, 30, "deflate の1段目：前に出てきた並びの「複写」に置きかえる（LZ77）", 18, weight="bold")]
    y = 70
    body.append(text(20, y, "差 3バイト目の列（4,096バイト、ほぼすべて 0）", 14))
    cw = 26
    for i in range(24):
        body.append(rect(20 + i * cw, y + 12, cw, 26, C_ZERO, "#ffffff"))
        body.append(text(20 + i * cw + cw / 2, y + 30, "00", 11, "middle", "#9ca3af", family=MONO))
    body.append(text(20 + 24 * cw + 10, y + 30, "…（4,096個）", 13, fill=MUTED))
    body.append(arrow(330, y + 52, 330, y + 84))
    y2 = y + 100
    items = [("00", "そのまま1バイト", C_KEY), ("複写", "1つ前から258バイト", "#fde68a"),
             ("複写", "1つ前から258バイト", "#fde68a"), ("…", "", "#ffffff"), ("複写", "1つ前から…", "#fde68a")]
    x = 20
    for s, sub, col in items:
        w = 70 if s in ("00", "…") else 150
        body.append(rect(x, y2, w, 44, col, "#9ca3af", 4))
        body.append(text(x + w / 2, y2 + 20, s, 14, "middle", weight="bold"))
        if sub:
            body.append(text(x + w / 2, y2 + 37, sub, 11, "middle", MUTED))
        x += w + 8
    body.append(text(20, y2 + 72, "1つの複写は「長さ」と「どれだけ前か」の2つの数で表す（最長258バイト）。"
                                   "4,096個の 0 が、1バイトと複写16個に縮む。", 13))
    body.append(text(20, y2 + 94, "同じ値が続く列ほど縮むので、0 が多い上位バイトを1か所に集めておくと効く。", 13))
    return svg(900, y2 + 112, body)


def measure(nb, read, step):
    tot = collections.Counter()
    hist = collections.Counter()
    sample = list(range(0, nb, step))
    for b in sample:
        data, (keys, vals, ranks) = read(b)
        k = np.array(keys, dtype="<u8")
        v = np.array(vals, dtype="<u2")
        r = np.frombuffer(ranks, np.uint8)
        hist.update(r.tolist())
        rec = np.zeros(len(k), dtype=[("k", "<u8"), ("v", "<u2"), ("r", "u1")])
        rec["k"], rec["v"], rec["r"] = k, v, r
        tot["fixed_raw"] += rec.nbytes
        tot["fixed_deflate"] += len(zlib.compress(rec.tobytes(), 9))
        d = np.diff(k, prepend=k[:1]).astype("<u8")
        rec["k"] = d
        tot["delta_fixed"] += len(zlib.compress(rec.tobytes(), 9))
        tot["adopted"] += len(data)
        # 項目ごとに別々に圧縮した場合（説明用）
        tot["sep_keys_planes"] += len(zlib.compress(d.view(np.uint8).reshape(-1, 8).T.tobytes(), 9))
        tot["sep_keys_plain"] += len(zlib.compress(d.tobytes(), 9))
        tot["sep_vals_planes"] += len(zlib.compress(v.view(np.uint8).reshape(-1, 2).T.tobytes(), 9))
        tot["sep_vals_plain"] += len(zlib.compress(v.tobytes(), 9))
        tot["sep_ranks"] += len(zlib.compress(r.tobytes(), 9))
    scale = nb / len(sample) / 1e6
    return {k: v * scale for k, v in tot.items()}, hist


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    figs = {"key_layout.svg": key_layout(), "hand_code.svg": hand_code_table(), "size_steps.svg": size_steps(),
            "lz77.svg": lz77_example()}
    if (PAGES / "perfect_compact_meta.json").exists():
        nb, read = load_block()
        stats, hist = measure(nb, read, max(1, nb // 300))
        figs["block_planes.svg"] = block_planes()
        figs["layout_compare.svg"] = layout_compare(stats)
        figs["rank_huffman.svg"] = rank_huffman(hist)
        print({k: round(v, 1) for k, v in stats.items()})
    else:
        print("data/pages がないので、区画の図は作りません")
    for name, s in figs.items():
        (OUT / name).write_text(s, encoding="utf-8")
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
