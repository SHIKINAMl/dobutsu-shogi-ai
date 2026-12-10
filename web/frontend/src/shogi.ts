// 盤面の表示や指し手の組み立てに使う、ルールまわりの小さな関数（動物将棋・京都将棋で共通）

import type { PositionJson, Side } from "./types";
import type { VariantUI } from "./variants";

export const SIDE_NAME: Record<Side, string> = { sente: "先手", gote: "後手" };

const COLS = "ABCDE";
export const squareName = (row: number, col: number) => COLS[col] + (row + 1);

export function parseSquare(s: string): [number, number] {
  return [Number(s[1]) - 1, COLS.indexOf(s[0])];
}

/** 指し手の文字列（"B3B2" や "C*B2"）から、動かした先のマスを返す */
export function moveTarget(move: string): [number, number] {
  return parseSquare(move.slice(2, 4));
}

/** 指し手を、駒の絵（文字）と日本語で（例: { emoji: "🐤", text: "ひよこ B3→B2 成" }、{ emoji: "歩", text: "歩 E5→E4 →飛" }） */
export function moveLabel(move: string, before: PositionJson, v: VariantUI): { emoji: string; text: string } {
  if (move[1] === "*") {
    const info = v.pieces[move[0]];
    return { emoji: info.label, text: `${v.kanji ? "" : info.name + " "}打 ${move.slice(2)}` };
  }
  const [r, c] = parseSquare(move.slice(0, 2));
  const cell = before.board[r]?.[c];
  if (!cell) return { emoji: "", text: `${move.slice(0, 2)}→${move.slice(2, 4)}` };
  const info = v.pieces[cell.piece];
  const toRow = Number(move[3]) - 1;
  let suffix = "";
  if (v.promotes?.(cell.piece, cell.owner === "sente", toRow)) suffix = " 成";
  if (info.back) suffix = ` →${v.pieces[info.back].name}`;
  return { emoji: info.label, text: `${v.kanji ? "" : info.name + " "}${move.slice(0, 2)}→${move.slice(2, 4)}${suffix}` };
}

/** 局面の文字列（例 "gle/1c1/1C1/ELG b -"）を盤面に直す。棋譜をさかのぼって表示するときに使う。 */
export function parseSfen(sfen: string, v: VariantUI): PositionJson {
  const [boardPart, stm, handPart] = sfen.split(" ");
  const board = boardPart.split("/").map((row) => {
    const cells: PositionJson["board"][number] = [];
    for (const ch of row) {
      if (/[1-9]/.test(ch)) for (let i = 0; i < Number(ch); i++) cells.push(null);
      else cells.push({ piece: ch.toUpperCase(), owner: ch === ch.toUpperCase() ? "sente" : "gote" });
    }
    return cells;
  });
  const empty = () => Object.fromEntries(v.handKinds.map((k) => [k.kind, 0]));
  const hands: PositionJson["hands"] = { sente: empty(), gote: empty() };
  for (const ch of handPart === "-" ? "" : handPart) {
    const side: Side = ch === ch.toUpperCase() ? "sente" : "gote";
    hands[side][ch.toUpperCase()] = (hands[side][ch.toUpperCase()] ?? 0) + 1;
  }
  return { sfen, board, hands, side_to_move: stm === "b" ? "sente" : "gote", status: "ongoing" };
}

export function resultText(result: string, reason: string): string {
  if (result === "ongoing") return "";
  const winner = result === "sente_win" ? "先手" : "後手";
  const why: Record<string, string> = {
    catch: "ライオンを取った",
    try: "トライ（ライオンが相手の陣地に入った）",
    checkmate: "詰み",
    repetition: "千日手（同じ局面を3回目に作った側の負け）",
  };
  return `${winner}の勝ち${why[reason] ? `（${why[reason]}）` : ""}`;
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
