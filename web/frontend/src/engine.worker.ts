// Web Worker: C++ エンジン（WebAssembly）を読み込み、メインスレッドからの呼び出しに答える。
// 重い探索をここで動かすので、AI が考えている間も画面は固まらない。
import createDobutsu from "@engine-wasm";

const ready = createDobutsu().then((m) => {
  m.seed((Math.random() * 2 ** 32) >>> 0);
  return m;
});

// 強化学習AIの重み（約1MB）。初めて使うときに一度だけ読み込む
let azLoaded: Promise<void> | null = null;
function loadAz(url: string): Promise<void> {
  azLoaded ??= (async () => {
    const m = await ready;
    const res = await fetch(url);
    if (!res.ok) throw new Error(`学習したネットを読み込めません（${res.status}）`);
    const r = JSON.parse(m.az_load(new Uint8Array(await res.arrayBuffer()))) as { ok?: boolean; error?: string };
    if (r.error) throw new Error(r.error);
  })().catch((e) => {
    azLoaded = null; // 次に呼ばれたときに読み直す
    throw e;
  });
  return azLoaded;
}

self.onmessage = async (ev: MessageEvent<{ id: number; method: "state" | "think" | "analyze" | "children" | "ranked_child_key" | "position_keys" | "greedy_scores" | "kyoto_state" | "kyoto_think" | "kyoto_analyze" | "az_think"; args: (string | number)[] }>) => {
  const { id, method, args } = ev.data;
  try {
    const m = await ready;
    if (method === "az_think") {
      // args: 重みファイルの URL, 開始局面, 指し手, 読む回数
      const [url, start, moves, sims] = args;
      await loadAz(String(url));
      self.postMessage({ id, result: JSON.parse(m.az_think(String(start), String(moves), Number(sims))) });
      return;
    }
    const fn = m[method] as (...a: (string | number)[]) => string;
    self.postMessage({ id, result: JSON.parse(fn(...args)) });
  } catch (e) {
    self.postMessage({ id, error: e instanceof Error ? e.message : String(e) });
  }
};
