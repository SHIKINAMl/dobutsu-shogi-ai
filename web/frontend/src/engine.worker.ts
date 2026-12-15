// Web Worker: C++ エンジン（WebAssembly）を読み込み、メインスレッドからの呼び出しに答える。
// 重い探索をここで動かすので、AI が考えている間も画面は固まらない。
import createDobutsu from "@engine-wasm";

const ready = createDobutsu().then((m) => {
  m.seed((Math.random() * 2 ** 32) >>> 0);
  return m;
});

// 強化学習AIの重み（1〜2MB）。ファイルは初めて使うときに一度だけ取りに行く。
// エンジンはゲームごとに1つのネットしか持てないので、同じゲームの別のネット（AlphaZero型と AlphaGo型）を
// 交互に使うときは、そのつど読み込み直す（読み込みは数ミリ秒）
const azBytes = new Map<string, Promise<Uint8Array>>();
const azCurrent = new Map<string, string>(); // ゲーム → いま読み込んでいるネットの URL
function fetchAz(url: string): Promise<Uint8Array> {
  let p = azBytes.get(url);
  if (p) return p;
  p = (async () => {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`学習したネットを読み込めません（${res.status}）`);
    return new Uint8Array(await res.arrayBuffer());
  })().catch((e) => {
    azBytes.delete(url); // 次に呼ばれたときに取り直す
    throw e;
  });
  azBytes.set(url, p);
  return p;
}
async function loadAz(game: string, url: string): Promise<void> {
  if (azCurrent.get(game) === url) return;
  const bytes = await fetchAz(url);
  const m = await ready;
  const r = JSON.parse(m.az_load(bytes)) as { ok?: boolean; error?: string };
  if (r.error) throw new Error(r.error);
  azCurrent.set(game, url);
}

self.onmessage = async (ev: MessageEvent<{ id: number; method: "state" | "think" | "analyze" | "children" | "ranked_child_key" | "position_keys" | "kyoto_state" | "kyoto_think" | "kyoto_analyze" | "az_think" | "kyoto_az_think" | "mcts_think"; args: (string | number)[] }>) => {
  const { id, method, args } = ev.data;
  try {
    const m = await ready;
    if (method === "az_think" || method === "kyoto_az_think") {
      // args: 重みファイルの URL, 開始局面, 指し手, 読む回数, MCTS-Solver を使うか（1 / 0）
      const [url, start, moves, sims, solver] = args;
      await loadAz(method, String(url));
      self.postMessage({ id, result: JSON.parse(m[method](String(start), String(moves), Number(sims), Number(solver ?? 1) !== 0)) });
      return;
    }
    const fn = m[method] as (...a: (string | number)[]) => string;
    self.postMessage({ id, result: JSON.parse(fn(...args)) });
  } catch (e) {
    self.postMessage({ id, error: e instanceof Error ? e.message : String(e) });
  }
};
