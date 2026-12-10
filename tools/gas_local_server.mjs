// GAS の Web アプリの代わりに、手元で同じ API を出すサーバー（ブラウザ版の動作確認用）。
//   node tools/gas_local_server.mjs [区画形式のフォルダ=data/online] [ポート=8787]
//   ブラウザ版を VITE_PERFECT_API=http://localhost:8787/ でビルドすると、これを使う。
import http from "node:http";
import { loadGas } from "./gas_sim.mjs";

const [dir = "data/online", port = "8787"] = process.argv.slice(2);
const gas = loadGas(dir);
http.createServer((req, res) => {
  const url = new URL(req.url, "http://localhost");
  const t0 = performance.now();
  const body = JSON.stringify(gas.doGet({ keys: url.searchParams.get("keys") ?? "" }));
  res.writeHead(200, { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*" });
  res.end(body);
  console.log(`${new Date().toISOString()} keys=${(url.searchParams.get("keys") ?? "").split(",").length} ${(performance.now() - t0).toFixed(1)}ms`);
}).listen(Number(port), () => console.log(`GAS stand-in: http://localhost:${port}/ (data: ${dir})`));