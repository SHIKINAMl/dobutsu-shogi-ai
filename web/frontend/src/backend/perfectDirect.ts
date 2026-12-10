// ブラウザ版の Perfect / 指導用AI（表を Hugging Face などの静的なファイル置き場から直接読む版）。
//
// 表は direct 形式（python/dobutsu/online_table.py）。各局面に「最善手」も入っているので、
// 1手につき「今の局面」1つだけを引けばよい（Range で約45KBの区画を1回読む）。
// 索引（約480KB）は最初に1回だけ読む。

import type { AiInfo } from "../types";
import { cmp, moveValue, pick, type ChildInfo } from "./perfectOnline";

/** 表のファイルを置いた場所（末尾は /）。ビルド時に VITE_PERFECT_DATA_URL で渡す。空ならこの機能は使わない。 */
export const PERFECT_DATA_URL: string = (() => {
  const u = (import.meta.env.VITE_PERFECT_DATA_URL ?? "").trim();
  return u && !u.endsWith("/") ? u + "/" : u;
})();

interface Meta {
  format: string;
  count: number;
  block_size: number;
  num_blocks: number;
  entry_bytes: number;
}

interface Block {
  view: DataView;
  n: number;
}

let loading: Promise<{ meta: Meta; index: DataView }> | null = null;
let directUrl: string | null = null; // 転送（リダイレクト）先の URL。毎回の転送を省くために覚えておく
const blocks = new Map<number, Block>();
const MAX_BLOCKS = 256; // 覚えておく区画の数（約11MB）

function loadIndex() {
  loading ??= (async () => {
    const [m, ix] = await Promise.all([
      fetch(PERFECT_DATA_URL + "perfect_meta.json").then((r) => {
        if (!r.ok) throw new Error(`perfect_meta.json: HTTP ${r.status}`);
        return r.json() as Promise<Meta>;
      }),
      fetch(PERFECT_DATA_URL + "perfect_index.bin").then((r) => {
        if (!r.ok) throw new Error(`perfect_index.bin: HTTP ${r.status}`);
        return r.arrayBuffer();
      }),
    ]);
    if (m.format !== "dobutsu-perfect-direct-1") throw new Error(`表の形式が違います: ${m.format}`);
    return { meta: m, index: new DataView(ix) };
  })().catch((e) => {
    loading = null; // 次の呼び出しでやり直す
    throw e;
  });
  return loading;
}

async function fetchRange(start: number, end: number): Promise<ArrayBuffer> {
  for (let attempt = 0; attempt < 2; attempt++) {
    const url = directUrl ?? PERFECT_DATA_URL + "perfect_direct.bin";
    let res: Response;
    try {
      res = await fetch(url, { headers: { Range: `bytes=${start}-${end}` } });
    } catch {
      if (directUrl) { directUrl = null; continue; } // 署名付きURLの期限切れなど
      throw new Error("完全解析の表を読み込めませんでした（ネットワーク）");
    }
    if (res.status === 206) {
      if (res.url && res.url !== url) directUrl = res.url;
      return res.arrayBuffer();
    }
    res.body?.cancel();
    if (directUrl) { directUrl = null; continue; }
    if (res.status === 200) throw new Error("表の置き場所が範囲指定の読み込み（Range）に対応していません");
    throw new Error(`完全解析の表: HTTP ${res.status}`);
  }
  throw new Error("完全解析の表を読み込めませんでした");
}

async function getBlock(b: number, meta: Meta): Promise<Block> {
  const hit = blocks.get(b);
  if (hit) return hit;
  const n = Math.min(meta.block_size, meta.count - b * meta.block_size);
  const start = b * meta.block_size * meta.entry_bytes;
  const buf = await fetchRange(start, start + n * meta.entry_bytes - 1);
  if (buf.byteLength !== n * meta.entry_bytes) throw new Error("完全解析の表の読み込みが途中で切れました");
  const block = { view: new DataView(buf), n };
  if (blocks.size >= MAX_BLOCKS) blocks.delete(blocks.keys().next().value!);
  blocks.set(b, block);
  return block;
}

/** 局面の正規化キー（16進）→ { value: 元の表と同じ値, best: 最善手の番号 }。表になければ null */
export async function lookupDirect(keyHex: string): Promise<{ value: number; best: number } | null> {
  const { meta, index } = await loadIndex();
  const key = BigInt("0x" + keyHex);
  let lo = 0;
  let hi = meta.num_blocks;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (index.getBigUint64(mid * 8, true) <= key) lo = mid + 1;
    else hi = mid;
  }
  const b = lo - 1;
  if (b < 0) return null;
  const { view, n } = await getBlock(b, meta);
  lo = 0;
  hi = n;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (view.getBigUint64(mid * 8, true) < key) lo = mid + 1;
    else hi = mid;
  }
  if (lo >= n || view.getBigUint64(lo * 8, true) !== key) return null;
  return { value: view.getUint16(n * 8 + lo * 2, true), best: view.getUint8(n * 10 + lo) };
}

function scoreOf(value: number): number | null {
  if (value === 0) return null;
  const d = value & 0x7fff;
  return value & 0x8000 ? 100000 - d : -(100000 - d);
}

export interface DirectContext {
  key: string; // 今の局面の正規化キー
  children: ChildInfo[];
  /** 正規化した向きの局面 key で手 moveId を指したあとの、正規化キー（wasm で計算） */
  childKeyOf: (key: string, moveId: number) => Promise<string>;
  /** 指導用AIのランダムな手の候補（すぐ負けが決まる手と千日手で負ける手を除いた手） */
  safeMoves: () => Promise<string[]>;
}

/**
 * 表を引いて1手選ぶ。表にない局面なら null（呼び出し側で探索に任せる）。
 * accuracy=1 なら Perfect、accuracy<1 なら指導用AI（その確率で最善手、それ以外は安全な手からランダム）。
 */
export async function selectPerfectDirect(ctx: DirectContext, accuracy = 1): Promise<{ move: string; info: AiInfo } | null> {
  const { children } = ctx;
  if (children.length === 0) throw new Error("no legal move");
  const info = (score: number | null): AiInfo => ({ score, depth: null, nodes: null, seconds: null, pv: [] });

  // この手で勝てるなら、表を引かずに指す
  const winNow = children.filter((c) => c.terminal === "win" && !c.repetition_loss);
  if (winNow.length) return { move: pick(winNow).move, info: info(100000 - 1) };

  const entry = await lookupDirect(ctx.key);
  if (!entry) return null;

  if (Math.random() >= accuracy) {
    const safe = await ctx.safeMoves();
    if (safe.length) return { move: pick(safe), info: info(scoreOf(entry.value)) };
  }

  if (entry.best !== 255) {
    const target = await ctx.childKeyOf(ctx.key, entry.best);
    const same = children.filter((c) => c.key === target && !c.repetition_loss);
    if (same.length) return { move: pick(same).move, info: info(scoreOf(entry.value)) };
  }

  // 最善手が千日手で負けになる（または見つからない）ときだけ、合法手それぞれの子局面を引いて選び直す
  const raw = await Promise.all(children.map((c) => (c.terminal ? null : lookupDirect(c.key))));
  const values = children.map((c, i) => moveValue(c, raw[i]?.value ?? null)).sort((a, b) => cmp(a.rank, b.rank));
  const best = values.filter((v) => cmp(v.rank, values[0].rank) === 0);
  return { move: pick(best).move, info: info(scoreOf(entry.value)) };
}
