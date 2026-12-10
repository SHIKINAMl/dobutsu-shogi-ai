// gas/Code.gs を Node.js で動かす（GAS の UrlFetchApp・DriveApp などを、手元のファイルを読む偽物に置き換える）。
// テスト（tests/gas_harness.mjs）と、手元での動作確認用サーバー（tools/gas_local_server.mjs）が使う。
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

export function loadGas(dir) {
  const meta = JSON.parse(fs.readFileSync(path.join(dir, "perfect_meta.json"), "utf8"));
  const blocksPath = path.join(dir, "perfect_blocks.bin");
  const indexPath = path.join(dir, "perfect_index.bin");
  const toGasBytes = (buf) => Array.from(buf, (x) => (x > 127 ? x - 256 : x)); // GAS のバイト列は符号付き
  let rangeReads = 0;
  const cacheStore = new Map();

  const context = {
    console,
    ContentService: {
      MimeType: { JSON: "json" },
      createTextOutput: (s) => ({ setMimeType: () => ({ text: s }) }),
    },
    PropertiesService: {
      getScriptProperties: () => ({
        getProperty: (k) => ({ PERFECT_COUNT: String(meta.count), PERFECT_BLOCKS_ID: "blocks", PERFECT_INDEX_ID: "index" })[k] ?? null,
      }),
    },
    ScriptApp: { getOAuthToken: () => "token" },
    UrlFetchApp: {
      fetchAll: (reqs) => reqs.map((r) => {
        const m = /bytes=(\d+)-(\d+)/.exec(r.headers.Range);
        const [start, end] = [Number(m[1]), Number(m[2])];
        const fd = fs.openSync(blocksPath, "r");
        const buf = Buffer.alloc(end - start + 1);
        fs.readSync(fd, buf, 0, buf.length, start);
        fs.closeSync(fd);
        rangeReads++;
        return { getResponseCode: () => 206, getContent: () => toGasBytes(buf) };
      }),
    },
    DriveApp: {
      getFileById: (id) => ({ getBlob: () => ({ getBytes: () => toGasBytes(fs.readFileSync(id === "index" ? indexPath : blocksPath)) }) }),
    },
    CacheService: {
      getScriptCache: () => ({
        get: (k) => cacheStore.get(k) ?? null,
        getAll: (ks) => Object.fromEntries(ks.filter((k) => cacheStore.has(k)).map((k) => [k, cacheStore.get(k)])),
        put: (k, v) => cacheStore.set(k, v),
        putAll: (o) => Object.entries(o).forEach(([k, v]) => cacheStore.set(k, v)),
      }),
    },
    Utilities: {
      base64Encode: (bytes) => Buffer.from(Uint8Array.from(bytes, (x) => x & 0xff)).toString("base64"),
      base64Decode: (s) => toGasBytes(Buffer.from(s, "base64")),
    },
    Logger: { log: console.log },
  };
  vm.createContext(context);
  const here = path.dirname(fileURLToPath(import.meta.url));
  vm.runInContext(fs.readFileSync(path.join(here, "..", "gas", "Code.gs"), "utf8"), context);


  return {
    doGet: (params) => JSON.parse(context.doGet({ parameter: params }).text),
    stats: () => ({ rangeReads, cached: cacheStore.size > 0 }),
  };
}