// gas/Code.gs を Node.js で動かして結果を表示する（tests/test_online_table.py から呼ぶ）。
//   node tests/gas_harness.mjs <区画形式のフォルダ> <16進キー,16進キー,...>
import { loadGas } from "../tools/gas_sim.mjs";

const [dir, keys] = process.argv.slice(2);
const gas = loadGas(dir);
const first = gas.doGet({ keys });
const second = gas.doGet({ keys }); // 2回目は索引をキャッシュから読む
console.log(JSON.stringify({ result: first, second, ...gas.stats() }));