// 盤面の表示や指し手の組み立てに使う、ルールまわりの小さな関数

import type { HandLetter, PieceLetter, PositionJson, Side } from "./types";

export const PIECE_INFO: Record<PieceLetter, { name: string; emoji: string }> = {
  L: { name: "ライオン", emoji: "🦁" },
  E: { name: "ぞう", emoji: "🐘" },
  G: { name: "きりん", emoji: "🦒" },
  C: { name: "ひよこ", emoji: "🐤" },
  H: { name: "にわとり", emoji: "🐔" },
};

export const SIDE_NAME: Record<Side, string> = { sente: "先手", gote: "後手" };

/** 駒が動ける方向（先手から見て。[dRow, dCol]、dRow=-1 が前）。盤の駒に点で描く。 */
export const DIRECTIONS: Record<PieceLetter, [number, number][]> = {
  L: [[-1, -1], [-1, 0], [-1, 1], [0, -1], [0, 1], [1, -1], [1, 0], [1, 1]],
  E: [[-1, -1], [-1, 1], [1, -1], [1, 1]],
  G: [[-1, 0], [0, -1], [0, 1], [1, 0]],
  C: [[-1, 0]],
  H: [[-1, -1], [-1, 0], [-1, 1], [0, -1], [0, 1], [1, 0]],
};

export const squareName = (row: number, col: number) => "ABC"[col] + (row + 1);

export function parseSquare(s: string): [number, number] {
  return [Number(s[1]) - 1, "ABC".indexOf(s[0])];
}

/** 指し手の文字列（"B3B2" や "C*B2"）から、動かした先のマスを返す */
export function moveTarget(move: string): [number, number] {
  return parseSquare(move.slice(2, 4));
}

/** 指し手を、駒の絵と日本語で（例: { emoji: "🐤", text: "ひよこ B3→B2 成" }、{ emoji: "🐤", text: "ひよこ 打 B2" }） */
export function moveLabel(move: string, before: PositionJson): { emoji: string; text: string } {
  if (move[1] === "*") {
    const info = PIECE_INFO[move[0] as HandLetter];
    return { emoji: info.emoji, text: `${info.name} 打 ${move.slice(2)}` };
  }
  const [r, c] = parseSquare(move.slice(0, 2));
  const cell = before.board[r][c];
  if (!cell) return { emoji: "", text: `${move.slice(0, 2)}→${move.slice(2, 4)}` };
  const info = PIECE_INFO[cell.piece];
  const toRow = Number(move[3]) - 1;
  const promotes = cell.piece === "C" && toRow === (cell.owner === "sente" ? 0 : 3);
  return { emoji: info.emoji, text: `${info.name} ${move.slice(0, 2)}→${move.slice(2, 4)}${promotes ? " 成" : ""}` };
}

/** 指し手を日本語で（例: "B3→B2 ひよこ"、"ひよこを B2 に打つ"） */
export function describeMove(move: string, before?: PositionJson): string {
  if (move[1] === "*") {
    const p = move[0] as HandLetter;
    return `${PIECE_INFO[p].name}を${move.slice(2)}に打つ`;
  }
  let name = "";
  if (before) {
    const [r, c] = parseSquare(move.slice(0, 2));
    const cell = before.board[r][c];
    if (cell) name = " " + PIECE_INFO[cell.piece].name;
  }
  return `${move.slice(0, 2)}→${move.slice(2, 4)}${name}`;
}

/** 局面の文字列（例 "gle/1c1/1C1/ELG b -"）を盤面に直す。棋譜をさかのぼって表示するときに使う。 */
export function parseSfen(sfen: string): PositionJson {
  const [boardPart, stm, handPart] = sfen.split(" ");
  const board = boardPart.split("/").map((row) => {
    const cells: PositionJson["board"][number] = [];
    for (const ch of row) {
      if (/[1-3]/.test(ch)) for (let i = 0; i < Number(ch); i++) cells.push(null);
      else cells.push({ piece: ch.toUpperCase() as PieceLetter, owner: ch === ch.toUpperCase() ? "sente" : "gote" });
    }
    return cells;
  });
  const hands: PositionJson["hands"] = { sente: { C: 0, G: 0, E: 0 }, gote: { C: 0, G: 0, E: 0 } };
  for (const ch of handPart === "-" ? "" : handPart) {
    const side: Side = ch === ch.toUpperCase() ? "sente" : "gote";
    hands[side][ch.toUpperCase() as HandLetter]++;
  }
  return { sfen, board, hands, side_to_move: stm === "b" ? "sente" : "gote", status: "ongoing" };
}

export function resultText(result: string, reason: string): string {
  if (result === "ongoing") return "";
  const winner = result === "sente_win" ? "先手" : "後手";
  const why = { catch: "ライオンを取った", try: "トライ（ライオンが相手の陣地に入った）", repetition: "千日手（同じ局面を3回目に作った側の負け）", none: "" }[reason] ?? "";
  return `${winner}の勝ち${why ? `（${why}）` : ""}`;
}

export function scoreText(score: number | null | undefined): string {
  if (score === null || score === undefined) return "-";
  if (Math.abs(score) >= 99000) {
    const n = 100000 - Math.abs(score);
    return score > 0 ? `${n}手で勝ち` : `${n}手で負け`;
  }
  if (Math.abs(score) >= 19000) return score > 0 ? "勝ち確定" : "負け確定";
  return (score > 0 ? "+" : "") + score;
}
