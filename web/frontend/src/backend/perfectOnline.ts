// ブラウザ版の Perfect / 指導用AI。
// 完全解析の表は Google ドライブにあり、GAS の Web アプリ（gas/Code.gs）が引いてくれる。
// 子局面のキーは wasm のエンジンで計算し、合法手ぶんをまとめて1回で問い合わせる。

import type { AiInfo } from "../types";

/** GAS の Web アプリの URL（ビルド時に VITE_PERFECT_API で渡す）。空ならこの機能は使わない。 */
export const PERFECT_API: string = (import.meta.env.VITE_PERFECT_API ?? "").trim();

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

const cache = new Map<string, number | null>(); // 一度引いた局面は覚えておく（GAS の呼び出し回数を減らす）

async function lookup(keys: string[]): Promise<Map<string, number | null>> {
  const need = [...new Set(keys.filter((k) => !cache.has(k)))];
  if (need.length > 0) {
    let res: Response;
    try {
      res = await fetch(`${PERFECT_API}?keys=${need.join(",")}`);
    } catch {
      throw new Error("完全解析のサーバー（GAS）に接続できませんでした");
    }
    const body = (await res.json()) as { values?: (number | null)[]; error?: string };
    if (!res.ok || body.error || !body.values) throw new Error(`完全解析のサーバー: ${body.error ?? res.status}`);
    need.forEach((k, i) => cache.set(k, body.values![i]));
  }
  return new Map(keys.map((k) => [k, cache.get(k) ?? null]));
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

/**
 * 表を引いて1手選ぶ。accuracy=1 なら Perfect（勝ちは最短、負けは最長で粘る）。
 * accuracy<1 なら指導用AI: その確率で最善手、それ以外は「すぐ負けが決まる手」以外からランダム。
 */
export async function selectPerfectMove(children: ChildInfo[], accuracy = 1): Promise<{ move: string; info: AiInfo }> {
  if (children.length === 0) throw new Error("no legal move");
  const raw = await lookup(children.filter((c) => !c.terminal).map((c) => c.key));
  const values = children.map((c) => moveValue(c, c.terminal ? null : raw.get(c.key) ?? null)).sort((a, b) => cmp(a.rank, b.rank));
  const top = values[0].rank;
  const best = values.filter((v) => cmp(v.rank, top) === 0);
  let chosen = pick(best);
  if (Math.random() >= accuracy) {
    const ok = values.filter((v) => v.rank[0] !== 0 && !(v.outcome === "loss" && v.distance <= 2));
    chosen = pick(ok.length ? ok : best);
  }
  const b = best[0];
  const score = b.outcome === "win" ? 100000 - b.distance : b.outcome === "loss" ? -(100000 - b.distance) : null;
  return { move: chosen.move, info: { score, depth: null, nodes: null, seconds: null, pv: [] } };
}
