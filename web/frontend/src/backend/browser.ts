// ブラウザ版（GitHub Pages）のバックエンド。
// サーバー版（server.ts）と同じ関数を持ち、中身は C++ エンジンを WebAssembly にしたものを
// Web Worker で動かす。AI の思考用と、状態計算・解析用に Worker を2つ使う（解析で AI が止まらないように）。

import type {
  AgentSpec, AiInfo, Analysis, GameState, Mistake, MoveAnalysis, PlayerSpec, Review, ReviewPoint, ServerStatus, Side,
} from "../types";

import { cmp, moveValue, type ChildInfo } from "./perfectRank";
import { llmThink } from "../llm";
import { PERFECT_DATA_URL, childValues, decodeValue, describeOutcome, positionValue, selectPerfectDirect } from "./perfectDirect";
// 強化学習AIの重み（python -m dobutsu.rl.export で書き出したもの）。ビルドでサイトにコピーされ、その URL が入る
import azModelUrl from "../../../../models/alphazero_dobutsu.bin?url";
import kyotoAzModelUrl from "../../../../models/alphazero_kyoto.bin?url";
// 完全解析の最善手をまねてから自己対戦で鍛えたネット（AlphaGo型。しくみは AlphaZero型と同じで重みだけ違う）
import agModelUrl from "../../../../models/alphago_dobutsu.bin?url";

// 完全解析の表（サイトに置いた圧縮版）を使えるか
const HAS_PERFECT = PERFECT_DATA_URL !== "";

export const backendInfo: { mode: "server" | "browser"; perfectOnline: boolean } = { mode: "browser", perfectOnline: HAS_PERFECT };

// ---------- Worker の呼び出し ----------

type Method = "state" | "think" | "analyze" | "children" | "ranked_child_key" | "position_keys"
  | "kyoto_state" | "kyoto_think" | "kyoto_analyze" | "az_think" | "kyoto_az_think" | "mcts_think";
type Variant = "dobutsu" | "kyoto";

class EngineWorker {
  private worker = new Worker(new URL("../engine.worker.ts", import.meta.url), { type: "module" });
  private nextId = 1;
  private pending = new Map<number, { resolve: (v: unknown) => void; reject: (e: Error) => void }>();

  constructor() {
    this.worker.onmessage = (ev: MessageEvent<{ id: number; result?: unknown; error?: string }>) => {
      const p = this.pending.get(ev.data.id);
      if (!p) return;
      this.pending.delete(ev.data.id);
      if (ev.data.error) p.reject(new Error(ev.data.error));
      else p.resolve(ev.data.result);
    };
  }

  call<T>(method: Method, ...args: (string | number)[]): Promise<T> {
    const id = this.nextId++;
    return new Promise<T>((resolve, reject) => {
      this.pending.set(id, { resolve: resolve as (v: unknown) => void, reject });
      this.worker.postMessage({ id, method, args });
    });
  }
}

let workers: { ai: EngineWorker; aux: EngineWorker } | null = null;
const engine = () => (workers ??= { ai: new EngineWorker(), aux: new EngineWorker() });

// ---------- AI の一覧（完全解析を使うAIはローカル版のみ）----------

const AGENTS: AgentSpec[] = [
  { kind: "random", label: "ランダム", description: "指せる手からでたらめに選ぶ。いちばん弱い。", params: [], needs_perfect_table: false, available: true },
  { kind: "greedy", label: "1手読み", description: "1手先だけを見て、駒の損得などで手を選ぶ。", params: [], needs_perfect_table: false, available: true },
  {
    kind: "minimax", label: "Minimax", description: "決めた手数先まで、すべての手を読む。",
    params: [{ name: "depth", label: "読む深さ", type: "int", default: 3, min: 1, max: 5, step: 1 }],
    needs_perfect_table: false, available: true,
  },
  {
    kind: "alphabeta", label: "AlphaBeta", description: "むだな読みを省いて深く読む。探索AIでいちばん強い。",
    params: [
      { name: "depth", label: "読む深さ", type: "int", default: 6, min: 1, max: 16, step: 1 },
      { name: "time_limit", label: "1手の時間（秒）", type: "float", default: 0, min: 0, max: 5, step: 0.1 },
    ],
    needs_perfect_table: false, available: true,
  },
  {
    kind: "mcts", label: "純粋なMCTS（ネットなし）",
    description: "ネットを使わず、でたらめに終局まで指した勝率だけで手を選ぶ。学習が要らない。読む回数が多いほど強い。",
    params: [{ name: "simulations", label: "読む回数", type: "int", default: 1000, min: 10, max: 20000, step: 10 },
      { name: "playouts", label: "1局面のでたらめな対局の数", type: "int", default: 4, min: 1, max: 32, step: 1 },
      { name: "solver", label: "詰みを読み切る（MCTS-Solver）", type: "bool" as const, default: true, min: null, max: null, step: null }],
    needs_perfect_table: false, available: true,
  },
  {
    kind: "llm", label: "LLM（言語モデル）",
    description: "局面を文章で渡し、Claude（言語モデル）に手と理由を答えさせる。強くはないが、理由を言葉で説明する。あなた自身の API キーで動き、1手ごとに料金がかかる（キーはこのブラウザにだけ保存）。",
    params: [{ name: "smart", label: "賢いモデルを使う（料金が上がる）", type: "bool" as const, default: false, min: null, max: null, step: null },
      { name: "max_calls", label: "1局で呼ぶ回数の上限", type: "int", default: 60, min: 1, max: 300, step: 1 }],
    needs_perfect_table: false, available: true,
  },
  {
    kind: "alphazero", label: "AlphaZero型（強化学習）",
    description: "自己対戦だけで学んだニューラルネットの直感で、決めた回数だけ先を読む。読む回数が多いほど強い（そのぶん時間がかかる）。",
    params: [{ name: "simulations", label: "読む回数", type: "int", default: 200, min: 1, max: 1600, step: 1 },
      { name: "solver", label: "詰みを読み切る（MCTS-Solver）", type: "bool" as const, default: true, min: null, max: null, step: null }],
    needs_perfect_table: false, available: true,
  },
  {
    kind: "alphago", label: "AlphaGo型（完全解析＋強化学習）",
    description: "完全解析の最善手をまねて学んだあと、自己対戦で鍛えたニューラルネットの直感で、決めた回数だけ先を読む。",
    params: [{ name: "simulations", label: "読む回数", type: "int", default: 200, min: 1, max: 1600, step: 1 },
      { name: "solver", label: "詰みを読み切る（MCTS-Solver）", type: "bool" as const, default: true, min: null, max: null, step: null }],
    needs_perfect_table: false, available: true,
  },
  // 完全解析の表を読む（PERFECT_DATA_URL が設定されているときだけ）
  ...(HAS_PERFECT ? [
    {
      kind: "teacher", label: "手加減AI", description: "決めた割合だけ完全解析の最善手を指し、それ以外は決めた深さまで読んで指す。強さを調整できる。",
      params: [
        { name: "accuracy", label: "完全解析どおりに指す割合", type: "float" as const, default: 0.7, min: 0, max: 1, step: 0.05 },
        { name: "depth", label: "外したときの読みの深さ", type: "int" as const, default: 3, min: 1, max: 6, step: 1 },
      ],
      needs_perfect_table: true, available: true,
    },
    {
      kind: "perfect", label: "Perfect（完全解析）", description: "全局面の解析結果から、つねに最善手を指す。最強。",
      params: [], needs_perfect_table: true, available: true,
    },
  ] : []),
];

// 京都将棋のAI（完全解析はない）
const KYOTO_AGENTS: AgentSpec[] = [
  { kind: "random", label: "ランダム", description: "指せる手からでたらめに選ぶ。いちばん弱い。", params: [], needs_perfect_table: false, available: true },
  { kind: "greedy", label: "1手読み", description: "1手先だけを見て、駒の損得などで手を選ぶ。", params: [], needs_perfect_table: false, available: true },
  {
    kind: "minimax", label: "Minimax", description: "決めた手数先まで、すべての手を読む。",
    params: [{ name: "depth", label: "読む深さ", type: "int", default: 2, min: 1, max: 3, step: 1 }],
    needs_perfect_table: false, available: true,
  },
  {
    kind: "alphabeta", label: "AlphaBeta", description: "むだな読みを省いて深く読む。探索AIでいちばん強い。",
    params: [
      { name: "depth", label: "読む深さ", type: "int", default: 4, min: 1, max: 8, step: 1 },
      { name: "time_limit", label: "1手の時間（秒）", type: "float", default: 0, min: 0, max: 5, step: 0.1 },
    ],
    needs_perfect_table: false, available: true,
  },
  {
    kind: "mcts", label: "純粋なMCTS（ネットなし）",
    description: "ネットを使わず、でたらめに終局まで指した勝率だけで手を選ぶ。学習が要らない。読む回数が多いほど強い。",
    params: [{ name: "simulations", label: "読む回数", type: "int", default: 1000, min: 10, max: 20000, step: 10 },
      { name: "playouts", label: "1局面のでたらめな対局の数", type: "int", default: 4, min: 1, max: 32, step: 1 },
      { name: "solver", label: "詰みを読み切る（MCTS-Solver）", type: "bool" as const, default: true, min: null, max: null, step: null }],
    needs_perfect_table: false, available: true,
  },
  {
    kind: "llm", label: "LLM（言語モデル）",
    description: "局面を文章で渡し、Claude（言語モデル）に手と理由を答えさせる。強くはないが、理由を言葉で説明する。あなた自身の API キーで動き、1手ごとに料金がかかる（キーはこのブラウザにだけ保存）。",
    params: [{ name: "smart", label: "賢いモデルを使う（料金が上がる）", type: "bool" as const, default: false, min: null, max: null, step: null },
      { name: "max_calls", label: "1局で呼ぶ回数の上限", type: "int", default: 60, min: 1, max: 300, step: 1 }],
    needs_perfect_table: false, available: true,
  },
  {
    kind: "alphazero", label: "AlphaZero型（強化学習）",
    description: "自己対戦だけで学んだニューラルネットの直感で、決めた回数だけ先を読む。読む回数が多いほど強い（そのぶん時間がかかる）。",
    params: [{ name: "simulations", label: "読む回数", type: "int", default: 200, min: 1, max: 1600, step: 1 },
      { name: "solver", label: "詰みを読み切る（MCTS-Solver）", type: "bool" as const, default: true, min: null, max: null, step: null }],
    needs_perfect_table: false, available: true,
  },
];

/** 対局ごとに LLM を呼んだ回数（料金の上限のため） */
const llmCalls = new WeakMap<object, number>();
const agentsOf = (v: Variant) => (v === "kyoto" ? KYOTO_AGENTS : AGENTS);
const method = (v: Variant, m: "state" | "think" | "analyze"): Method => (v === "kyoto" ? `kyoto_${m}` : m);

function agentName(p: PlayerSpec): string {
  if (p.type === "human") return "人";
  const d = p.params?.depth;
  const t = Number(p.params?.time_limit ?? 0);
  switch (p.kind) {
    case "minimax": return `minimax(d${d ?? 3})`;
    case "alphabeta": return t > 0 ? `alphabeta(${t}s)` : `alphabeta(d${d ?? 6})`;
    case "teacher": return `teacher(${Math.round(Number(p.params?.accuracy ?? 0.7) * 100)}%,d${p.params?.depth ?? 3})`;
    case "llm": return `llm(${p.params?.smart === true ? "sonnet" : "haiku"})`;
    case "mcts": return `mcts(${Number(p.params?.simulations ?? 1000)}回${p.params?.solver === false ? "・Solverなし" : ""})`;
    case "alphazero":
    case "alphago":
      return `${p.kind}(${Number(p.params?.simulations ?? 200)}回${p.params?.solver === false ? "・Solverなし" : ""})`;
    default: return p.kind ?? "AI";
  }
}

// ---------- 1局ぶんの状態 ----------

type EngineState = Pick<GameState, "position" | "positions" | "moves" | "ply" | "legal_moves" | "result" | "end_reason" | "repetition_warning">;

interface Session {
  id: string;
  variant: Variant;
  start: string;
  moves: string[];
  players: Record<Side, PlayerSpec>;
  aiInfo: (AiInfo | null)[];
  thinking: boolean;
  paused: boolean;
  version: number;
  error: string | null;
  aiDelay: number;
  engine: EngineState | null;
  listeners: Set<(s: GameState) => void>;
  running: boolean;
}

const sessions = new Map<string, Session>();

function snapshot(s: Session): GameState {
  const e = s.engine!;
  return {
    id: s.id, variant: s.variant, version: s.version, ...e,
    players: {
      sente: { ...s.players.sente, name: agentName(s.players.sente) },
      gote: { ...s.players.gote, name: agentName(s.players.gote) },
    },
    thinking: s.thinking, paused: s.paused, ai_info: s.aiInfo, error: s.error,
  };
}

async function refresh(s: Session): Promise<GameState> {
  const e = await engine().aux.call<EngineState & { error?: string }>(method(s.variant, "state"), s.start, s.moves.join(" "));
  if (e.error) throw new Error(e.error);
  s.engine = e;
  return emit(s);
}

function emit(s: Session): GameState {
  const st = snapshot(s);
  s.listeners.forEach((f) => f(st));
  return st;
}

function get(id: string): Session {
  const s = sessions.get(id);
  if (!s) throw new Error("対局が見つかりません");
  return s;
}

const bothAi = (s: Session) => s.players.sente.type === "ai" && s.players.gote.type === "ai";
const aiToMove = (s: Session) =>
  !!s.engine && s.engine.result === "ongoing" && s.players[s.engine.position.side_to_move].type === "ai";
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function runAi(s: Session) {
  if (s.running) return;
  s.running = true;
  try {
    while (aiToMove(s) && !s.paused) {
      const version = s.version;
      const p = s.players[s.engine!.position.side_to_move];
      s.thinking = true;
      emit(s);
      const t0 = performance.now();
      let r: AiInfo & { move?: string; error?: string; proof?: number; dist?: number };
      if (s.variant === "dobutsu" && (p.kind === "perfect" || p.kind === "teacher")) {
        const moves = s.moves.join(" ");
        const c = await engine().aux.call<{ key: string; moves: ChildInfo[]; error?: string }>("children", s.start, moves);
        if (c.error) throw new Error(c.error);
        const accuracy = p.kind === "perfect" ? 1 : Number(p.params?.accuracy ?? 0.7);
        const sel = await selectPerfectDirect({
          key: c.key,
          children: c.moves,
          childKeyOf: async (key, id) => {
            const k = await engine().aux.call<{ key?: string; error?: string }>("ranked_child_key", key, id);
            if (!k.key) throw new Error(k.error ?? "ranked_child_key");
            return k.key;
          },
          fallbackMoves: async () => {
            // 3手読みで「すぐ負けが決まる手」と千日手で負ける手を除き、残りの中で AlphaBeta（決めた深さ）の評価値がいちばん高い手
            type Row = { move: string; score: number; repetition_loss: boolean };
            const depth = Math.max(1, Math.min(6, Number(p.params?.depth ?? 3)));
            const [safety, rows] = await Promise.all([
              engine().aux.call<Row[]>("analyze", s.start, moves, 3),
              depth === 3 ? Promise.resolve(null) : engine().aux.call<Row[]>("analyze", s.start, moves, depth),
            ]);
            const safe = new Set(safety.filter((x) => !x.repetition_loss && x.score > -99000).map((x) => x.move));
            const cands = (rows ?? safety).filter((x) => safe.has(x.move));
            const top = Math.max(...cands.map((x) => x.score));
            return cands.filter((x) => x.score === top).map((x) => x.move);
          },
        }, accuracy);
        if (sel) {
          r = { ...sel.info, move: sel.move, seconds: (performance.now() - t0) / 1000 };
        } else {
          // 表にない局面（手加減AIがライオンを取らなかった後など）は、AlphaBeta に任せる
          r = await engine().ai.call<AiInfo & { move?: string; error?: string }>("think", s.start, moves, "alphabeta", 8, 0);
        }
      } else if (p.kind === "llm") {
        // 1局で LLM を呼ぶ回数に上限を設け、料金が上がりすぎないようにする
        const used = llmCalls.get(s) ?? 0;
        if (used >= Number(p.params?.max_calls ?? 60)) {
          r = { score: null, depth: null, nodes: null, seconds: 0, pv: [], error: `LLM を呼ぶ回数が1局の上限（${Number(p.params?.max_calls ?? 60)}回）に達しました` };
        } else {
          llmCalls.set(s, used + 1);
          const a = await llmThink(s.variant, s.engine!.position.sfen, s.engine!.legal_moves, p.params?.smart === true);
          r = { score: null, depth: null, nodes: null, seconds: a.seconds, pv: a.move ? [a.move] : [], move: a.move, error: a.error, comment: a.comment };
        }
      } else if (p.kind === "mcts") {
        r = await engine().ai.call<AiInfo & { move?: string; error?: string }>(
          "mcts_think", s.variant === "kyoto" ? 1 : 0, s.start, s.moves.join(" "),
          Number(p.params?.simulations ?? 1000), Number(p.params?.playouts ?? 4), p.params?.solver === false ? 0 : 1);
      } else if (p.kind === "alphazero" || p.kind === "alphago") {
        const kyoto = s.variant === "kyoto";
        const url = kyoto ? kyotoAzModelUrl : p.kind === "alphago" ? agModelUrl : azModelUrl;
        r = await engine().ai.call<AiInfo & { move?: string; error?: string }>(
          kyoto ? "kyoto_az_think" : "az_think", url,
          s.start, s.moves.join(" "), Number(p.params?.simulations ?? 200), p.params?.solver === false ? 0 : 1);
      } else {
        r = await engine().ai.call<AiInfo & { move?: string; error?: string }>(
          method(s.variant, "think"), s.start, s.moves.join(" "), p.kind ?? "", Number(p.params?.depth ?? 6), Number(p.params?.time_limit ?? 0));
      }
      if (bothAi(s)) {
        const rest = s.aiDelay * 1000 - (performance.now() - t0);
        if (rest > 0) await sleep(rest);
      }
      if (s.version !== version) continue; // 思考中に待った・対局者の変更があった
      if (r.error || !r.move) {
        s.error = `${agentName(p)}: ${r.error ?? "no move"}`;
        break;
      }
      s.moves.push(r.move);
      s.aiInfo.push({ score: r.score, depth: r.depth, nodes: r.nodes, seconds: r.seconds, pv: r.pv,
        win_in: r.proof === 1 ? r.dist ?? null : null, comment: r.comment ?? null });
      s.version++;
      s.thinking = false;
      await refresh(s);
    }
  } catch (e) {
    s.error = e instanceof Error ? e.message : String(e);
  } finally {
    s.running = false;
    s.thinking = false;
    if (s.engine) emit(s);
  }
}

// ---------- サーバー版と同じ関数 ----------

export const api = {
  status: async (): Promise<ServerStatus> => ({ perfect: "missing", perfect_error: null }),
  agents: async (variant: string = "dobutsu"): Promise<AgentSpec[]> => agentsOf(variant as Variant),

  newGame: async (sente: PlayerSpec, gote: PlayerSpec, aiDelay: number, start?: string, variant: string = "dobutsu"): Promise<GameState> => {
    const v = variant as Variant;
    for (const p of [sente, gote]) {
      if (p.type === "ai" && !agentsOf(v).some((a) => a.kind === p.kind)) throw new Error(`ブラウザ版では使えないAIです: ${p.kind}`);
    }
    const s: Session = {
      id: Math.random().toString(36).slice(2, 14), variant: v, start: start ?? "", moves: [], players: { sente, gote },
      aiInfo: [], thinking: false, paused: false, version: 0, error: null, aiDelay, engine: null,
      listeners: new Set(), running: false,
    };
    sessions.set(s.id, s);
    const st = await refresh(s);
    void runAi(s);
    return st;
  },

  move: async (id: string, move: string): Promise<GameState> => {
    const s = get(id);
    if (!s.engine || s.engine.result !== "ongoing") throw new Error("対局は終わっています");
    if (s.players[s.engine.position.side_to_move].type !== "human") throw new Error("いまはAIの手番です");
    if (!s.engine.legal_moves.includes(move)) throw new Error(`不正な手です: ${move}`);
    s.moves.push(move);
    s.aiInfo.push(null);
    s.version++;
    const st = await refresh(s);
    void runAi(s);
    return st;
  },

  undo: async (id: string, plies?: number): Promise<GameState> => {
    const s = get(id);
    if (s.moves.length > 0) {
      if (plies === undefined) {
        s.moves.pop();
        if (!bothAi(s)) {
          // 人の手番まで戻す（手番は手数の偶奇で決まる。開始局面の手番から数える）
          const startSide: Side = s.engine!.positions[0].split(" ")[1] === "b" ? "sente" : "gote";
          const sideAt = (ply: number): Side => (ply % 2 === 0 ? startSide : startSide === "sente" ? "gote" : "sente");
          while (s.moves.length > 0 && s.players[sideAt(s.moves.length)].type === "ai") s.moves.pop();
        }
      } else {
        s.moves.splice(Math.max(0, s.moves.length - plies));
      }
      s.aiInfo.splice(s.moves.length);
      if (bothAi(s)) s.paused = true;
      s.version++;
    }
    s.error = null;
    const st = await refresh(s);
    void runAi(s);
    return st;
  },

  setPlayers: async (id: string, players: { sente?: PlayerSpec; gote?: PlayerSpec }): Promise<GameState> => {
    const s = get(id);
    s.players = { ...s.players, ...players };
    s.version++;
    s.error = null;
    const st = emit(s);
    void runAi(s);
    return st;
  },

  pause: async (id: string, paused: boolean): Promise<GameState> => {
    const s = get(id);
    s.paused = paused;
    s.version++;
    const st = emit(s);
    void runAi(s);
    return st;
  },

  analysis: async (id: string, ply: number, depth: number): Promise<Analysis> => {
    const s = get(id);
    const p = Math.max(0, Math.min(ply, s.moves.length));
    const rows = await engine().aux.call<{ move: string; score: number; repetition_loss: boolean }[]>(
      method(s.variant, "analyze"), s.start, s.moves.slice(0, p).join(" "), Math.max(1, Math.min(depth, s.variant === "kyoto" ? 6 : 10)));
    if (!HAS_PERFECT || s.variant === "kyoto") {
      rows.sort((a, b) => b.score - a.score);
      const moves: MoveAnalysis[] = rows.map((r) => ({
        move: r.move, search_score: r.score, repetition_loss: r.repetition_loss, perfect: null, best: r.score === rows[0].score,
      }));
      return { ply: p, perfect_available: false, position: null, moves };
    }
    // 完全解析の表を引く: 合法手それぞれの子局面と、今の局面
    const c = await engine().aux.call<{ key: string; moves: ChildInfo[] }>("children", s.start, s.moves.slice(0, p).join(" "));
    const score = new Map(rows.map((r) => [r.move, r.score]));
    const [raw, here] = await Promise.all([
      childValues(c.moves),
      c.moves.length ? positionValue(c.key, c.moves.some((m) => m.terminal === "win")) : Promise.resolve(null),
    ]);
    const vals = c.moves.map((m, i) => ({ c: m, v: moveValue(m, raw[i]) }));
    vals.sort((a, b) => cmp(a.v.rank, b.v.rank) || (score.get(b.c.move) ?? 0) - (score.get(a.c.move) ?? 0));
    const top = vals[0]?.v.rank;
    const moves: MoveAnalysis[] = vals.map(({ c: m, v }) => ({
      move: m.move, search_score: score.get(m.move) ?? null, repetition_loss: m.repetition_loss,
      perfect: { outcome: v.outcome, distance: v.distance, text: describeOutcome(v.outcome, v.distance) },
      best: !!top && cmp(v.rank, top) === 0,
    }));
    const pv = c.moves.length ? decodeValue(here) : null;
    return {
      ply: p, perfect_available: true, moves,
      position: pv && { ...pv, text: describeOutcome(pv.outcome, pv.distance) },
    };
  },

  review: async (id: string): Promise<Review> => {
    const s = get(id);
    if (!HAS_PERFECT || s.variant === "kyoto") return { available: false, points: [], mistakes: [] };
    const ps = await engine().aux.call<{ key: string; stm: Side; status: string; win_now: boolean }[]>(
      "position_keys", s.start, s.moves.join(" "));
    // 各局面の結果（手番側から見て）
    const local = await Promise.all(ps.map(async (q) => {
      if (q.status !== "ongoing") return { outcome: "loss" as const, distance: 0 }; // 手番側はもう負けている
      return decodeValue(await positionValue(q.key, q.win_now));
    }));
    const flip = (v: { outcome: string; distance: number }) => ({
      outcome: (v.outcome === "win" ? "loss" : v.outcome === "loss" ? "win" : v.outcome) as ReviewPoint["outcome"],
      distance: v.distance,
    });
    const points: ReviewPoint[] = local.map((v, i) => ({ ply: i, ...(ps[i].stm === "sente" ? v : flip(v)) }));
    const mistakes: Mistake[] = [];
    s.moves.forEach((mv, i) => {
      const before = local[i];
      const after = flip(local[i + 1]); // 指した側から見た、指した後の結果
      let kind: Mistake["kind"] | null = null;
      let text = "";
      if (before.outcome === "win" && after.outcome !== "win") {
        kind = "missed_win";
        text = after.outcome === "unknown" ? "勝ちを逃した手" : "勝ちから負けになった手";
      } else if (before.outcome === "unknown" && after.outcome === "loss") {
        kind = "lost";
        text = `この手で負けが決まった（${after.distance}手で決着）`;
      }
      if (kind) mistakes.push({ ply: i + 1, move: mv, mover: ps[i].stm, kind, text });
    });
    return { available: true, points, mistakes };
  },
};

export function subscribe(id: string, onState: (s: GameState) => void): () => void {
  const s = sessions.get(id);
  if (!s) return () => {};
  s.listeners.add(onState);
  if (s.engine) onState(snapshot(s));
  return () => s.listeners.delete(onState);
}
