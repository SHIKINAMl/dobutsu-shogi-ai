// ブラウザ版の Perfect / 手加減AI（完全解析の表の圧縮版を、GitHub Pages などから直接読む）。
//
// 表は compact 形式（python/dobutsu/compact_table.py に詳しい説明）。
// - 各局面に最善手（1手読みで並べた順位）が入っているので、1手につき「今の局面」1つだけを引けばよい
// - 4,096局面ずつ deflate で圧縮した区画（約2KB）を HTTP の範囲指定（Range）で1つ読み、ブラウザ標準の機能で解凍する
// - 勝ち1手の局面（ライオンを取れる・トライできる）は表にない。表を引く前に、エンジンで確かめる
// 索引（約720KB）は最初に1回だけ読む。

import type { AiInfo } from "../types";
import { cmp, moveValue, pick, type ChildInfo } from "./perfectRank";

/** 表のファイルを置いた場所（末尾は /）。ビルド時に VITE_PERFECT_DATA_URL で渡す。空ならこの機能は使わない。 */
export const PERFECT_DATA_URL: string = (() => {
  const u = (import.meta.env.VITE_PERFECT_DATA_URL ?? "").trim();
  return u && !u.endsWith("/") ? u + "/" : u;
})();

const FORMAT = "dobutsu-perfect-compact-1";
export const WIN_IN_1 = 0x8000 | 1;

interface Meta {
  format: string;
  count: number;
  num_blocks: number;
}

interface Index {
  meta: Meta;
  firstKeys: BigUint64Array;
  offsets: BigUint64Array;
}

interface Block {
  keys: BigUint64Array;
  values: Uint16Array;
  ranks: Uint8Array;
}

let loading: Promise<Index> | null = null;
let directUrl: string | null = null; // 転送（リダイレクト）されたときの転送先。毎回の転送を省く
const blocks = new Map<number, Block>();
const MAX_BLOCKS = 512; // 覚えておく区画の数（解凍後で約23MB）

const fileUrl = (name: string) => new URL(name, new URL(PERFECT_DATA_URL, location.href)).href;

function loadIndex(): Promise<Index> {
  loading ??= (async () => {
    const [meta, ix] = await Promise.all([
      fetch(fileUrl("perfect_compact_meta.json")).then((r) => {
        if (!r.ok) throw new Error(`perfect_compact_meta.json: HTTP ${r.status}`);
        return r.json() as Promise<Meta>;
      }),
      fetch(fileUrl("perfect_compact_index.bin")).then((r) => {
        if (!r.ok) throw new Error(`perfect_compact_index.bin: HTTP ${r.status}`);
        return r.arrayBuffer();
      }),
    ]);
    if (meta.format !== FORMAT) throw new Error(`表の形式が違います: ${meta.format}`);
    const nb = meta.num_blocks;
    if (ix.byteLength !== 8 * (2 * nb + 1)) throw new Error("perfect_compact_index.bin の大きさが合いません");
    return { meta, firstKeys: new BigUint64Array(ix, 0, nb), offsets: new BigUint64Array(ix, 8 * nb, nb + 1) };
  })().catch((e) => {
    loading = null; // 次の呼び出しでやり直す
    throw e;
  });
  return loading;
}

async function fetchRange(start: number, end: number): Promise<ArrayBuffer> {
  for (let attempt = 0; attempt < 2; attempt++) {
    const url = directUrl ?? fileUrl("perfect_compact.bin");
    let res: Response;
    try {
      res = await fetch(url, { headers: { Range: `bytes=${start}-${end}` } });
    } catch {
      if (directUrl) { directUrl = null; continue; } // 署名付きURLの期限切れなど
      throw new Error("完全解析の表を読み込めませんでした（ネットワーク）");
    }
    if (res.status === 206) {
      if (res.redirected && res.url) directUrl = res.url;
      return res.arrayBuffer();
    }
    res.body?.cancel();
    if (directUrl) { directUrl = null; continue; }
    if (res.status === 200) throw new Error("表の置き場所が範囲指定の読み込み（Range）に対応していません");
    throw new Error(`完全解析の表: HTTP ${res.status}`);
  }
  throw new Error("完全解析の表を読み込めませんでした");
}

async function inflate(data: ArrayBuffer): Promise<Uint8Array> {
  const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

/** 区画を解凍して、キー（差を足し戻す）・結果の値・最善手の順位に分ける（compact_table.decode_block と同じ） */
function decodeBlock(raw: Uint8Array, firstKey: bigint): Block {
  if (raw.length % 11 !== 0) throw new Error("完全解析の表の区画が壊れています");
  const n = raw.length / 11;
  const keys = new BigUint64Array(n);
  let k = firstKey;
  for (let i = 0; i < n; i++) {
    // 差は8バイトをバイトの位置ごとに分けて持っている。下位4バイトと上位4バイトを別々に組み立てる
    const lo = (raw[i] | raw[n + i] << 8 | raw[2 * n + i] << 16 | raw[3 * n + i] << 24) >>> 0;
    const hi = (raw[4 * n + i] | raw[5 * n + i] << 8 | raw[6 * n + i] << 16 | raw[7 * n + i] << 24) >>> 0;
    k += (BigInt(hi) << 32n) | BigInt(lo);
    keys[i] = k;
  }
  const values = new Uint16Array(n);
  for (let i = 0; i < n; i++) values[i] = raw[8 * n + i] | raw[9 * n + i] << 8;
  return { keys, values, ranks: raw.slice(10 * n) };
}

async function getBlock(b: number, ix: Index): Promise<Block> {
  const hit = blocks.get(b);
  if (hit) return hit;
  const start = Number(ix.offsets[b]);
  const end = Number(ix.offsets[b + 1]) - 1;
  const buf = await fetchRange(start, end);
  if (buf.byteLength !== end - start + 1) throw new Error("完全解析の表の読み込みが途中で切れました");
  const block = decodeBlock(await inflate(buf), ix.firstKeys[b]);
  if (blocks.size >= MAX_BLOCKS) blocks.delete(blocks.keys().next().value!);
  blocks.set(b, block);
  return block;
}

/** 局面の正規化キー（16進）→ { value: 元の表と同じ値, best: 最善手の順位 }。表になければ null */
export async function lookupDirect(keyHex: string): Promise<{ value: number; best: number } | null> {
  const ix = await loadIndex();
  const key = BigInt("0x" + keyHex);
  let lo = 0;
  let hi = ix.meta.num_blocks;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (ix.firstKeys[mid] <= key) lo = mid + 1;
    else hi = mid;
  }
  const b = lo - 1;
  if (b < 0) return null;
  const { keys, values, ranks } = await getBlock(b, ix);
  lo = 0;
  hi = keys.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (keys[mid] < key) lo = mid + 1;
    else hi = mid;
  }
  if (lo >= keys.length || keys[lo] !== key) return null;
  return { value: values[lo], best: ranks[lo] };
}

function scoreOf(value: number): number | null {
  if (value === 0) return null;
  const d = value & 0x7fff;
  return value & 0x8000 ? 100000 - d : -(100000 - d);
}

export interface DirectContext {
  key: string; // 今の局面の正規化キー
  children: ChildInfo[];
  /** 正規化した向きの局面 key で、順位 rank の手を指したあとの正規化キー（wasm で計算） */
  childKeyOf: (key: string, rank: number) => Promise<string>;
  /** 手加減AIが最善手を外すときの候補（すぐ負けが決まる手・千日手で負ける手を除いた中で、AlphaBeta の評価値が最も高い手） */
  fallbackMoves: () => Promise<string[]>;
}

/**
 * 表を引いて1手選ぶ。表にない局面なら null（呼び出し側で探索に任せる）。
 * accuracy=1 なら Perfect、accuracy<1 なら手加減AI（その確率で最善手、それ以外は AlphaBeta で読んだ手）。
 */
export async function selectPerfectDirect(ctx: DirectContext, accuracy = 1): Promise<{ move: string; info: AiInfo } | null> {
  const { children } = ctx;
  if (children.length === 0) throw new Error("no legal move");
  const info = (score: number | null): AiInfo => ({ score, depth: null, nodes: null, seconds: null, pv: [] });

  // この手で勝てるなら、表を引かずに指す（勝ち1手の局面は表に入っていない）
  const winNow = children.filter((c) => c.terminal === "win" && !c.repetition_loss);
  if (winNow.length) return { move: pick(winNow).move, info: info(100000 - 1) };

  const entry = await lookupDirect(ctx.key);
  if (!entry) return null;

  if (Math.random() >= accuracy) {
    const fb = await ctx.fallbackMoves();
    if (fb.length) return { move: pick(fb), info: info(scoreOf(entry.value)) };
  }

  if (entry.best !== 255) {
    const target = await ctx.childKeyOf(ctx.key, entry.best);
    const same = children.filter((c) => c.key === target && !c.repetition_loss);
    if (same.length) return { move: pick(same).move, info: info(scoreOf(entry.value)) };
  }

  // 最善手が千日手で負けになる（または見つからない）ときだけ、合法手それぞれの子局面を引いて選び直す。
  // 相手がすぐ勝てる子局面は表にないので、値（相手の勝ち1手）をここで補う
  const raw = await Promise.all(children.map(async (c) => {
    if (c.terminal) return null;
    if (c.opp_wins_now) return WIN_IN_1;
    return (await lookupDirect(c.key))?.value ?? null;
  }));
  const values = children.map((c, i) => moveValue(c, raw[i])).sort((a, b) => cmp(a.rank, b.rank));
  const best = values.filter((v) => cmp(v.rank, values[0].rank) === 0);
  return { move: pick(best).move, info: info(scoreOf(entry.value)) };
}

// ---------- 解析・形勢グラフ用 ----------

export type PerfectOutcome = "win" | "loss" | "unknown" | "not_in_table";

/** 表の値を、手番側から見た結果に直す（null は表にない） */
export function decodeValue(value: number | null): { outcome: PerfectOutcome; distance: number } {
  if (value === null) return { outcome: "not_in_table", distance: 0 };
  if (value === 0) return { outcome: "unknown", distance: 0 };
  return { outcome: value & 0x8000 ? "win" : "loss", distance: value & 0x7fff };
}

/** 結果を日本語で（Python の perfect.describe と同じ） */
export function describeOutcome(outcome: PerfectOutcome, distance: number): string {
  if (outcome === "win") return `勝ち（${distance}手で決着）`;
  if (outcome === "loss") return `負け（${distance}手で決着）`;
  if (outcome === "unknown") return "どちらも勝ちに持ち込めない";
  return "表にない局面";
}

/** 局面の値（手番側から見て）。winNow なら表を引かずに勝ち1手 */
export async function positionValue(key: string, winNow: boolean): Promise<number | null> {
  if (winNow) return WIN_IN_1;
  return (await lookupDirect(key))?.value ?? null;
}

/** 合法手それぞれの子局面の値（相手から見て）。決着する手は null（moveValue が terminal で判断する） */
export async function childValues(children: ChildInfo[]): Promise<(number | null)[]> {
  return Promise.all(children.map(async (c) => {
    if (c.terminal) return null;
    if (c.opp_wins_now) return WIN_IN_1;
    return (await lookupDirect(c.key))?.value ?? null;
  }));
}
