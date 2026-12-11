// Web Worker: C++ エンジン（WebAssembly）を読み込み、メインスレッドからの呼び出しに答える。
// 重い探索をここで動かすので、AI が考えている間も画面は固まらない。
import createDobutsu from "@engine-wasm";

const ready = createDobutsu().then((m) => {
  m.seed((Math.random() * 2 ** 32) >>> 0);
  return m;
});

self.onmessage = async (ev: MessageEvent<{ id: number; method: "state" | "think" | "analyze" | "children" | "ranked_child_key" | "position_keys" | "greedy_scores" | "kyoto_state" | "kyoto_think" | "kyoto_analyze"; args: (string | number)[] }>) => {
  const { id, method, args } = ev.data;
  try {
    const m = await ready;
    const fn = m[method] as (...a: (string | number)[]) => string;
    self.postMessage({ id, result: JSON.parse(fn(...args)) });
  } catch (e) {
    self.postMessage({ id, error: e instanceof Error ? e.message : String(e) });
  }
};
