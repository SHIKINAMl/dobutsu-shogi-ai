// サーバー（python/dobutsu/web）とやり取りするデータの型

export type Side = "sente" | "gote";
// 駒の文字（動物将棋: C G E L H、京都将棋: P R T L S B G N K）。持ち駒は組の文字
export type PieceLetter = string;
export type HandLetter = string;

export interface Cell {
  piece: PieceLetter;
  owner: Side;
}

export interface PositionJson {
  sfen: string;
  board: (Cell | null)[][]; // board[row][col]、row 0 が「1」の段（後手側）
  hands: Record<Side, Record<HandLetter, number>>;
  side_to_move: Side;
  status: "ongoing" | "sente_win" | "gote_win";
  in_check?: boolean; // 京都将棋: 手番側に王手がかかっている
}

export interface PlayerSpec {
  type: "human" | "ai";
  kind?: string | null;
  params?: Record<string, number | boolean>;
}

export interface PlayerState extends PlayerSpec {
  name: string;
}

export interface AiInfo {
  score: number | null;
  depth: number | null;
  nodes: number | null;
  seconds: number | null;
  pv: string[];
  /** 強化学習AI（MCTS-Solver）が勝ちを読み切ったときの、決着までの手数 */
  win_in?: number | null;
  /** AI のひとこと（LLM が答えた理由など） */
  comment?: string | null;
}

export interface GameState {
  id: string;
  variant?: "dobutsu" | "kyoto";
  version: number;
  position: PositionJson;
  positions: string[];
  moves: string[];
  ply: number;
  legal_moves: string[];
  result: "ongoing" | "sente_win" | "gote_win";
  end_reason: "none" | "catch" | "try" | "checkmate" | "repetition";
  repetition_warning: boolean;
  players: Record<Side, PlayerState>;
  thinking: boolean;
  paused: boolean;
  ai_info: (AiInfo | null)[];
  error: string | null;
}

export interface ParamSpec {
  name: string;
  label: string;
  type: "int" | "float" | "bool";
  default: number | boolean;
  min: number | null;
  max: number | null;
  step: number | null;
}

export interface AgentSpec {
  kind: string;
  label: string;
  description: string;
  params: ParamSpec[];
  needs_perfect_table: boolean;
  available: boolean;
}

export interface PerfectJson {
  outcome: "win" | "loss" | "unknown" | "not_in_table";
  distance: number;
  text: string;
}

export interface MoveAnalysis {
  move: string;
  search_score: number | null;
  repetition_loss: boolean;
  perfect: PerfectJson | null;
  best: boolean;
}

export interface Analysis {
  ply: number;
  perfect_available: boolean;
  position: PerfectJson | null;
  moves: MoveAnalysis[];
}

export interface ReviewPoint {
  ply: number;
  outcome: PerfectJson["outcome"];
  distance: number;
}

export interface Mistake {
  ply: number;
  move: string;
  mover: Side;
  kind: "missed_win" | "lost";
  text: string;
}

export interface Review {
  available: boolean;
  points: ReviewPoint[];
  mistakes: Mistake[];
}

export interface ServerStatus {
  perfect: "missing" | "loading" | "ready" | "error";
  perfect_error: string | null;
}
