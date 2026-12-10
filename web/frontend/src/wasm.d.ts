// Emscripten が出力するモジュール（src/wasm/dobutsu.mjs）の型。vite.config.ts の alias で @engine-wasm として読み込む
declare module "@engine-wasm" {
  export interface DobutsuModule {
    state(start: string, moves: string): string;
    think(start: string, moves: string, kind: string, depth: number, timeLimit: number): string;
    analyze(start: string, moves: string, depth: number): string;
    children(start: string, moves: string): string;
    canonical_child_key(keyHex: string, moveId: number): string;
    seed(s: number): void;
  }
  const createDobutsu: () => Promise<DobutsuModule>;
  export default createDobutsu;
}
