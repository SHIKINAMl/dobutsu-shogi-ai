// 手元で圧縮版の表を配るサーバー（ブラウザ版の動作確認用）。
// GitHub Pages と同じように、Range（範囲指定の読み込み）に対応する。CORS も許可する。
//
//   node tools/static_range_server.mjs [フォルダ=data/pages] [ポート=8788]
//   ブラウザ版を VITE_PERFECT_DATA_URL=http://localhost:8788/ で動かすと、これを使う。
import fs from "node:fs";
import http from "node:http";
import path from "node:path";

const [dir = "data/pages", port = "8788"] = process.argv.slice(2);
const counts = { range: 0, full: 0 };

http.createServer((req, res) => {
  const url = new URL(req.url, "http://localhost");
  const cors = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Range", "Access-Control-Expose-Headers": "Content-Range" };
  if (req.method === "OPTIONS") return res.writeHead(204, cors).end();
  const file = path.join(dir, path.basename(url.pathname));
  if (!fs.existsSync(file) || !fs.statSync(file).isFile()) return res.writeHead(404, cors).end();
  const size = fs.statSync(file).size;
  const m = /^bytes=(\d+)-(\d+)$/.exec(req.headers.range ?? "");
  if (m) {
    const [start, end] = [Number(m[1]), Math.min(Number(m[2]), size - 1)];
    counts.range++;
    res.writeHead(206, { ...cors, "Content-Range": `bytes ${start}-${end}/${size}`, "Content-Length": end - start + 1 });
    fs.createReadStream(file, { start, end }).pipe(res);
  } else {
    counts.full++;
    res.writeHead(200, { ...cors, "Content-Length": size });
    fs.createReadStream(file).pipe(res);
  }
  console.log(`${req.method} ${url.pathname} ${req.headers.range ?? ""} counts=${JSON.stringify(counts)}`);
}).listen(Number(port), () => console.log(`static range server: http://localhost:${port}/ (data: ${dir})`));