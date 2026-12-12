// Emscripten が出力するモジュール（src/wasm/dobutsu.mjs）の型。vite.config.ts の alias で @engine-wasm として読み込む
declare module "@engine-wasm" {
  export interface DobutsuModule {
    state(start: string, moves: string): string;
    think(start: string, moves: string, kind: string, depth: number, timeLimit: number): string;
    analyze(start: string, moves: string, depth: number): string;
    children(start: string, moves: string): string;
    ranked_child_key(keyHex: string, rank: number): string;
    position_keys(start: string, moves: string): string;
    kyoto_state(start: string, moves: string): string;
    kyoto_think(start: string, moves: string, kind: string, depth: number, timeLimit: number): string;
    kyoto_analyze(start: string, moves: string, depth: number): string;
    greedy_scores(start: string, moves: string): string;
    seed(s: number): void;
    /** 強化学習AIの重みファイル（models/alphazero_<game>.bin）の中身を読み込む。どちらのゲーム用かはファイルに書いてある */
    az_load(bytes: Uint8Array): string;
    /** 学習したネット＋MCTS で simulations 回読んで1手を選ぶ（think と同じ形の JSON） */
    az_think(start: string, moves: string, simulations: number): string;
    kyoto_az_think(start: string, moves: string, simulations: number): string;
  }
  const createDobutsu: () => Promise<DobutsuModule>;
  export default createDobutsu;
}
