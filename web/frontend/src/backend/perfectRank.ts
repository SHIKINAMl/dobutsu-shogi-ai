// 完全解析の表の値から、手の良さを比べるための共通の型と関数（ブラウザ版の Perfect・指導用AI・解析が使う）。

export interface ChildInfo {
  move: string;
  key: string; // 子局面の正規化キー（16進）
  terminal: "win" | "loss" | null; // この手で決着するなら、指した側から見た勝敗
  repetition_loss: boolean;
  opp_wins_now?: boolean; // 子局面で相手がすぐ勝てる（圧縮版の表には入っていない）
}

export type Outcome = "win" | "loss" | "unknown" | "not_in_table";
export interface MoveValue {
  move: string;
  outcome: Outcome; // 指した側から見た結果
  distance: number;
  rank: [number, number];
}

/** 子局面の値（相手から見た値）を、指した側から見た結果に直す。Python の perfect.rank_key と同じ順位付け。 */
export function moveValue(c: ChildInfo, raw: number | null): MoveValue {
  let outcome: Outcome;
  let distance = 0;
  if (c.terminal) {
    outcome = c.terminal;
    distance = 1;
  } else if (raw === null) {
    outcome = "not_in_table";
  } else if (raw === 0) {
    outcome = "unknown";
  } else if (raw & 0x8000) {
    outcome = "loss"; // 相手の勝ち
    distance = (raw & 0x7fff) + 1;
  } else {
    outcome = "win"; // 相手の負け
    distance = raw + 1;
  }
  const rank: [number, number] = c.repetition_loss ? [0, 0]
    : outcome === "win" ? [3, -distance]
    : outcome === "loss" ? [1, distance]
    : [2, 0];
  return { move: c.move, outcome, distance, rank };
}

export const cmp = (a: [number, number], b: [number, number]) => b[0] - a[0] || b[1] - a[1];
export const pick = <T,>(xs: T[]) => xs[Math.floor(Math.random() * xs.length)];
