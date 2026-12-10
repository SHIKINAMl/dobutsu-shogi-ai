"""京都将棋のルールを、C++コアとは独立に素朴に書いた参照実装。

速さは気にせず「読んで正しいと分かる」ことを優先している。
C++コアの合法手生成をこの実装と照らし合わせてテストする（perft の値を比べる）。

    python tests/reference_kyoto.py 3      # 初期局面から深さ 1〜3 の perft を表示
"""

from __future__ import annotations

import sys
import time

ROWS = COLS = 5
SENTE, GOTE = 0, 1

# 先手から見た向き (行の増減, 列の増減)。行が減る向きが「前」
GOLD = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, 0)]
STEPS = {
    "P": [(-1, 0)],
    "T": GOLD,
    "G": GOLD,
    "S": [(-1, -1), (-1, 0), (-1, 1), (1, -1), (1, 1)],
    "N": [(-2, -1), (-2, 1)],
    "K": [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)],
}
SLIDES = {
    "R": [(-1, 0), (1, 0), (0, -1), (0, 1)],
    "B": [(-1, -1), (-1, 1), (1, -1), (1, 1)],
    "L": [(-1, 0)],
}
FLIP = {"P": "R", "R": "P", "T": "L", "L": "T", "S": "B", "B": "S", "G": "N", "N": "G", "K": "K"}
# 持ち駒は組で持つ。組の名前は表の面の文字
KIND = {"P": "P", "R": "P", "T": "T", "L": "T", "S": "S", "B": "S", "G": "G", "N": "G"}
KINDS = "PTSG"


def sq_name(r: int, c: int) -> str:
    return "ABCDE"[c] + str(r + 1)


class Pos:
    """board[r][c] は None か (手番, 面の文字)。hands[手番] は組の文字 → 枚数。"""

    def __init__(self, board, hands, stm):
        self.board = board
        self.hands = hands
        self.stm = stm

    @staticmethod
    def initial() -> Pos:
        return Pos.parse("pgkst/5/5/5/TSKGP b -")

    @staticmethod
    def parse(s: str) -> Pos:
        board_s, stm_s, hand_s = s.split()
        board = []
        for row in board_s.split("/"):
            cells = []
            for ch in row:
                if ch.isdigit():
                    cells += [None] * int(ch)
                else:
                    cells.append((SENTE if ch.isupper() else GOTE, ch.upper()))
            board.append(cells)
        hands = [{k: 0 for k in KINDS}, {k: 0 for k in KINDS}]
        for ch in "" if hand_s == "-" else hand_s:
            hands[SENTE if ch.isupper() else GOTE][KIND[ch.upper()]] += 1
        return Pos(board, hands, SENTE if stm_s == "b" else GOTE)

    def copy(self) -> Pos:
        return Pos([row[:] for row in self.board], [dict(h) for h in self.hands], self.stm)

    def targets(self, r: int, c: int) -> list[tuple[int, int]]:
        """(r, c) の駒が利いているマス。"""
        color, face = self.board[r][c]
        s = 1 if color == SENTE else -1
        out = []
        for dr, dc in STEPS.get(face, []):
            rr, cc = r + dr * s, c + dc * s
            if 0 <= rr < ROWS and 0 <= cc < COLS:
                out.append((rr, cc))
        for dr, dc in SLIDES.get(face, []):
            rr, cc = r + dr * s, c + dc * s
            while 0 <= rr < ROWS and 0 <= cc < COLS:
                out.append((rr, cc))
                if self.board[rr][cc] is not None:
                    break
                rr, cc = rr + dr * s, cc + dc * s
        return out

    def king(self, color: int) -> tuple[int, int]:
        for r in range(ROWS):
            for c in range(COLS):
                if self.board[r][c] == (color, "K"):
                    return r, c
        raise ValueError("no king")

    def attacked(self, sq: tuple[int, int], by: int) -> bool:
        for r in range(ROWS):
            for c in range(COLS):
                x = self.board[r][c]
                if x is not None and x[0] == by and sq in self.targets(r, c):
                    return True
        return False

    def play(self, move: str) -> Pos:
        p = self.copy()
        if move[1] == "*":
            face = move[0]
            r, c = int(move[3]) - 1, "ABCDE".index(move[2])
            p.board[r][c] = (self.stm, face)
            p.hands[self.stm][KIND[face]] -= 1
        else:
            r1, c1 = int(move[1]) - 1, "ABCDE".index(move[0])
            r2, c2 = int(move[3]) - 1, "ABCDE".index(move[2])
            color, face = p.board[r1][c1]
            if p.board[r2][c2] is not None:
                p.hands[self.stm][KIND[p.board[r2][c2][1]]] += 1
            p.board[r1][c1] = None
            p.board[r2][c2] = (color, FLIP[face])  # 動いた駒は裏返る（玉はそのまま）
        p.stm = 1 - self.stm
        return p

    def legal_moves(self) -> list[str]:
        moves = []
        for r in range(ROWS):
            for c in range(COLS):
                x = self.board[r][c]
                if x is None or x[0] != self.stm:
                    continue
                for rr, cc in self.targets(r, c):
                    y = self.board[rr][cc]
                    if y is None or y[0] != self.stm:
                        moves.append(sq_name(r, c) + sq_name(rr, cc))
        for kind in KINDS:
            if self.hands[self.stm][kind] == 0:
                continue
            for face in (kind, FLIP[kind]):
                for r in range(ROWS):
                    for c in range(COLS):
                        if self.board[r][c] is None:
                            moves.append(face + "*" + sq_name(r, c))
        # 自玉が取られる手は指せない
        return [m for m in moves if not (lambda q: q.attacked(q.king(self.stm), 1 - self.stm))(self.play(m))]


def perft(pos: Pos, depth: int) -> int:
    if depth == 0:
        return 1
    moves = pos.legal_moves()
    if depth == 1:
        return len(moves)
    return sum(perft(pos.play(m), depth - 1) for m in moves)


if __name__ == "__main__":
    depth = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    start = Pos.initial()
    for d in range(1, depth + 1):
        t = time.perf_counter()
        print(d, perft(start, d), f"({time.perf_counter() - t:.1f}s)")
