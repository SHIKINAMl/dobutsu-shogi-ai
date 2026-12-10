// 手元で表のファイルを配るサーバー（ブラウザ版の動作確認用。Hugging Face のような転送つきの置き場所を真似る）。
// Range（範囲指定の読み込み）と CORS に対応し、Hugging Face と同じように
// /resolve/<ファイル> へのアクセスを、署名付きURL風の /files/<ファイル>?sig=... へ転送（302）する。
//
//   node tools/static_range_server.mjs [フォルダ=data/pages] [ポート=8788]
//   ブラウザ版を VITE_PERFECT_DATA_URL=http://localhost:8788/resolve/ でビルドすると、これを使う。
import fs from "node:fs";
import http from "node:http";
import path from "node:path";

const [dir = "data/pages", port = "8788"] = process.argv.slice(2);
const counts = { redirect: 0, range: 0, full: 0 };

http.createServer((req, res) => {
  const url = new URL(req.url, "http://localhost");
  const cors = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Range", "Access-Control-Expose-Headers": "Content-Range" };
  if (req.method === "OPTIONS") return res.writeHead(204, cors).end();
  if (url.pathname.startsWith("/resolve/")) {
    counts.redirect++;
    const name = url.pathname.slice("/resolve/".length);
    return res.writeHead(302, { ...cors, Location: `/files/${name}?sig=${Date.now()}` }).end();
  }
  if (!url.pathname.startsWith("/files/")) return res.writeHead(404, cors).end();
  const file = path.join(dir, path.basename(url.pathname));
  if (!fs.existsSync(file)) return res.writeHead(404, cors).end();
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
}).listen(Number(port), () => console.log(`static range server: http://localhost:${port}/resolve/ (data: ${dir})`));
