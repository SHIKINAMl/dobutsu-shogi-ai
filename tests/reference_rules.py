"""動物将棋のルールを、C++コアとは独立に素朴に書いた参照実装。

速さは気にせず「読んで正しいと分かる」ことを優先している。
C++コアの合法手生成・勝敗判定をこの実装と照らし合わせてテストする。

    python tests/reference_rules.py 6      # 初期局面から深さ 1〜6 の perft を表示
"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field

ROWS, COLS = 4, 3
SENTE, GOTE = 0, 1

# 先手から見た動ける向き (行の増減, 列の増減)。行が減る向きが「前」
STEPS = {
    "L": [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)],
    "G": [(-1, 0), (1, 0), (0, -1), (0, 1)],
    "E": [(-1, -1), (-1, 1), (1, -1), (1, 1)],
    "C": [(-1, 0)],
    "H": [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, 0)],
}
HAND_ORDER = "CGE"


def sq_name(r: int, c: int) -> str:
    return "ABC"[c] + str(r + 1)


def parse_sq(s: str) -> tuple[int, int]:
    return int(s[1]) - 1, "ABC".index(s[0].upper())


@dataclass
class Pos:
    # board[r][c] は None か (手番, 駒の文字)
    board: list[list[tuple[int, str] | None]]
    side: int
    hands: list[dict[str, int]] = field(default_factory=lambda: [{}, {}])

    @staticmethod
    def parse(text: str) -> "Pos":
        rows_text, side_text, hand_text = text.split()
        board = []
        for row_text in rows_text.split("/"):
            row: list[tuple[int, str] | None] = []
            for ch in row_text:
                if ch.isdigit():
                    row.extend([None] * int(ch))
                else:
                    row.append((SENTE if ch.isupper() else GOTE, ch.upper()))
            assert len(row) == COLS, text
            board.append(row)
        assert len(board) == ROWS, text
        hands: list[dict[str, int]] = [{}, {}]
        if hand_text != "-":
            for ch in hand_text:
                owner = SENTE if ch.isupper() else GOTE
                hands[owner][ch.upper()] = hands[owner].get(ch.upper(), 0) + 1
        return Pos(board, SENTE if side_text == "b" else GOTE, hands)

    def text(self) -> str:
        rows = []
        for row in self.board:
            s, gap = "", 0
            for cell in row:
                if cell is None:
                    gap += 1
                    continue
                if gap:
                    s += str(gap)
                    gap = 0
                owner, kind = cell
                s += kind if owner == SENTE else kind.lower()
            if gap:
                s += str(gap)
            rows.append(s)
        hand = ""
        for owner in (SENTE, GOTE):
            for kind in HAND_ORDER:
                n = self.hands[owner].get(kind, 0)
                hand += (kind if owner == SENTE else kind.lower()) * n
        return f"{'/'.join(rows)} {'b' if self.side == SENTE else 'w'} {hand or '-'}"

    def find_lion(self, owner: int) -> tuple[int, int] | None:
        for r in range(ROWS):
            for c in range(COLS):
                if self.board[r][c] == (owner, "L"):
                    return r, c
        return None

    def winner(self) -> int | None:
        """決着していれば勝った側、していなければ None。"""
        me, other = self.side, 1 - self.side
        my_lion = self.find_lion(me)
        if my_lion is None:
            return other  # ライオンを取られた
        if self.find_lion(other) is None:
            return me
        # 相手陣の最奥: 先手なら1段目(r=0)、後手なら4段目(r=3)
        goal = 0 if me == SENTE else ROWS - 1
        if my_lion[0] == goal:
            return me  # トライして、相手に取られなかった
        return None

    def moves(self) -> list[str]:
        if self.winner() is not None:
            return []
        result = []
        sign = 1 if self.side == SENTE else -1
        for r in range(ROWS):
            for c in range(COLS):
                cell = self.board[r][c]
                if cell is None or cell[0] != self.side:
                    continue
                for dr, dc in STEPS[cell[1]]:
                    nr, nc = r + dr * sign, c + dc * sign
                    if not (0 <= nr < ROWS and 0 <= nc < COLS):
                        continue
                    target = self.board[nr][nc]
                    if target is not None and target[0] == self.side:
                        continue
                    result.append(sq_name(r, c) + sq_name(nr, nc))
        for kind in HAND_ORDER:
            if self.hands[self.side].get(kind, 0) == 0:
                continue
            for r in range(ROWS):
                for c in range(COLS):
                    if self.board[r][c] is None:
                        result.append(f"{kind}*{sq_name(r, c)}")
        return sorted(result)

    def play(self, move: str) -> "Pos":
        board = [row[:] for row in self.board]
        hands = [dict(self.hands[0]), dict(self.hands[1])]
        me = self.side
        if move[1] == "*":
            kind = move[0]
            r, c = parse_sq(move[2:])
            assert board[r][c] is None
            hands[me][kind] -= 1
            board[r][c] = (me, kind)
        else:
            fr, fc = parse_sq(move[:2])
            tr, tc = parse_sq(move[2:])
            owner, kind = board[fr][fc]
            assert owner == me
            target = board[tr][tc]
            if target is not None:
                captured = target[1]
                if captured != "L":
                    captured = "C" if captured == "H" else captured
                    hands[me][captured] = hands[me].get(captured, 0) + 1
            goal = 0 if me == SENTE else ROWS - 1
            if kind == "C" and tr == goal:
                kind = "H"
            board[fr][fc] = None
            board[tr][tc] = (me, kind)
        return Pos(board, 1 - me, hands)


INITIAL = "gle/1c1/1C1/ELG b -"


def perft(pos: Pos, depth: int) -> int:
    if depth == 0:
        return 1
    moves = pos.moves()
    if depth == 1:
        return len(moves)
    return sum(perft(pos.play(m), depth - 1) for m in moves)


def main() -> None:
    max_depth = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    start = Pos.parse(INITIAL)
    assert start.text() == INITIAL
    for d in range(1, max_depth + 1):
        t = time.perf_counter()
        n = perft(start, d)
        print(f"depth {d}: {n:>12,d}  ({time.perf_counter() - t:.2f}s)")


if __name__ == "__main__":
    main()
