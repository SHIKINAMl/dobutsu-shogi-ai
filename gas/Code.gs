/**
 * 動物将棋の完全解析の表を引く Web API（Google Apps Script）。
 *
 * ブラウザ版（GitHub Pages）の Perfect / 指導用AI が使う。
 * 表は Google ドライブに置いた区画形式のファイル（python/dobutsu/online_table.py で作る）で、
 * 1回の呼び出しでは、必要な区画（1区画 約40KB）だけを Drive API の範囲指定で読む。
 *
 *   GET <WebアプリのURL>?keys=<16進のキー>,<16進のキー>,...
 *   → {"values": [32769, 0, null, ...]}   // 元の表と同じ値（null は表にない局面）
 *
 * スクリプトのプロパティ（設定方法は gas/README.md）:
 *   PERFECT_BLOCKS_ID  perfect_blocks.bin のファイルID
 *   PERFECT_INDEX_ID   perfect_index.bin のファイルID
 *   PERFECT_COUNT      局面数（perfect_meta.json の count）
 */

const BLOCK_SIZE = 4096; // perfect_meta.json の block_size と同じ
const ENTRY_BYTES = 10; // キー 8 バイト + 結果 2 バイト
const MAX_KEYS = 64; // 1回に引ける局面の数（合法手は多くても数十）
const INDEX_CACHE_KEY = "perfect_index_v1";
const CACHE_CHUNK = 90000; // CacheService は1項目 100KB まで

function doGet(e) {
  try {
    const param = String((e && e.parameter && e.parameter.keys) || "").trim();
    if (!param) return json_({ error: "keys がありません" });
    const hex = param.split(",").filter(Boolean);
    if (hex.length > MAX_KEYS) return json_({ error: `keys は ${MAX_KEYS} 個まで` });
    const keys = hex.map((h) => {
      if (!/^[0-9a-fA-F]{1,16}$/.test(h)) throw new Error(`不正なキー: ${h}`);
      return BigInt("0x" + h);
    });
    return json_({ values: lookupMany_(keys) });
  } catch (err) {
    return json_({ error: String(err && err.message ? err.message : err) });
  }
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

/** キーの配列 → 値（数値か null）の配列 */
function lookupMany_(keys) {
  const props = PropertiesService.getScriptProperties();
  const count = Number(props.getProperty("PERFECT_COUNT"));
  const blocksId = props.getProperty("PERFECT_BLOCKS_ID");
  if (!count || !blocksId) throw new Error("スクリプトのプロパティが設定されていません");
  const index = loadIndex_(props.getProperty("PERFECT_INDEX_ID"));
  const numBlocks = index.byteLength / 8;
  const indexView = new DataView(index.buffer, index.byteOffset, index.byteLength);

  // キーごとに区画を決める（索引の二分探索: 先頭のキーが key 以下である最後の区画）
  const blockOf = keys.map((key) => {
    let lo = 0;
    let hi = numBlocks;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (indexView.getBigUint64(mid * 8, true) <= key) lo = mid + 1;
      else hi = mid;
    }
    return lo - 1;
  });

  // 必要な区画をまとめて読む（UrlFetchApp.fetchAll で並列に）
  const blocks = [...new Set(blockOf.filter((b) => b >= 0))];
  const token = ScriptApp.getOAuthToken();
  const url = `https://www.googleapis.com/drive/v3/files/${blocksId}?alt=media`;
  const sizes = blocks.map((b) => Math.min(BLOCK_SIZE, count - b * BLOCK_SIZE));
  const requests = blocks.map((b, i) => {
    const start = b * BLOCK_SIZE * ENTRY_BYTES;
    return {
      url,
      headers: { Authorization: "Bearer " + token, Range: `bytes=${start}-${start + sizes[i] * ENTRY_BYTES - 1}` },
      muteHttpExceptions: true,
    };
  });
  const data = new Map();
  UrlFetchApp.fetchAll(requests).forEach((res, i) => {
    const code = res.getResponseCode();
    if (code !== 206 && code !== 200) throw new Error(`ドライブの読み込みに失敗しました（HTTP ${code}）`);
    data.set(blocks[i], { bytes: toUint8_(res.getContent()), n: sizes[i] });
  });

  // 区画の中を二分探索
  return keys.map((key, i) => {
    const b = blockOf[i];
    if (b < 0) return null;
    const { bytes, n } = data.get(b);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    let lo = 0;
    let hi = n;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (view.getBigUint64(mid * 8, true) < key) lo = mid + 1;
      else hi = mid;
    }
    if (lo < n && view.getBigUint64(lo * 8, true) === key) return view.getUint16(n * 8 + lo * 2, true);
    return null;
  });
}

/** 索引（約480KB）を読む。毎回ドライブから読むと遅いので、分割して CacheService に6時間置く。 */
function loadIndex_(indexId) {
  const cache = CacheService.getScriptCache();
  const head = cache.get(INDEX_CACHE_KEY);
  if (head) {
    const n = Number(head);
    const names = [];
    for (let i = 0; i < n; i++) names.push(`${INDEX_CACHE_KEY}_${i}`);
    const parts = cache.getAll(names);
    if (names.every((k) => parts[k])) {
      return toUint8_(Utilities.base64Decode(names.map((k) => parts[k]).join("")));
    }
  }
  if (!indexId) throw new Error("PERFECT_INDEX_ID が設定されていません");
  const bytes = DriveApp.getFileById(indexId).getBlob().getBytes();
  const b64 = Utilities.base64Encode(bytes);
  const chunks = {};
  let n = 0;
  for (let i = 0; i < b64.length; i += CACHE_CHUNK) chunks[`${INDEX_CACHE_KEY}_${n++}`] = b64.slice(i, i + CACHE_CHUNK);
  try {
    cache.putAll(chunks, 21600);
    cache.put(INDEX_CACHE_KEY, String(n), 21600);
  } catch (err) {
    // キャッシュに入らなくても動く（毎回ドライブから読むだけ）
  }
  return toUint8_(bytes);
}

/** GAS のバイト列（-128〜127 の数の配列）を Uint8Array にする */
function toUint8_(bytes) {
  return Uint8Array.from(bytes, (x) => x & 0xff);
}

/** 動作確認用: 初期局面を引いて、ログに出す（エディタから実行する） */
function testInitialPosition() {
  // 初期局面 "gle/1c1/1C1/ELG b -" の正規化キー（ブラウザ版のエンジンが計算するものと同じ）
  const key = PropertiesService.getScriptProperties().getProperty("TEST_KEY");
  if (!key) {
    Logger.log("TEST_KEY に、確認したい局面のキー（16進）を入れてください");
    return;
  }
  Logger.log(JSON.stringify(lookupMany_([BigInt("0x" + key)])));
}
