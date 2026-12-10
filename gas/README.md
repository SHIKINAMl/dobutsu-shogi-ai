# 完全解析の表を引く Web API（Google ドライブ + Google Apps Script）

> いまは Hugging Face に表を置いてブラウザから直接読む方式（[hf/UPLOAD.md](../hf/UPLOAD.md)）を使います。
> こちらは、もう1つの方法として残しています（両方設定した場合は Hugging Face が優先）。

ブラウザ版（GitHub Pages）で Perfect と指導用AIを使うための仕組みです。
表は 2.5GB あって GitHub Pages には置けないので、Google ドライブに置き、
GAS の Web アプリが「必要な区画（約40KB）だけ」を範囲指定で読んで返します。

```
ブラウザ（wasm のエンジン）
  │ 合法手それぞれの子局面のキーを計算して、まとめて1回で問い合わせる
  ▼
GAS の Web アプリ（gas/Code.gs）
  │ 索引（約480KB、キャッシュに6時間）で区画を決め、Drive API で区画だけを読む
  ▼
Google ドライブ（perfect_blocks.bin 2.47GB / perfect_index.bin 482KB）
```

表のファイルは**非公開のまま**で構いません。Web アプリは「自分として実行」するので、GAS だけが読めます。

## 1. 表を区画形式に変換する（手元で）

```powershell
uv run dobutsu-solve           # 表がまだなければ（約25分）
uv run dobutsu-online-table    # data/online/ に3つのファイルができる（数秒）
```

`data/online/perfect_meta.json` の `count`（局面数）を控えておきます。

## 2. Google ドライブにアップロードする

`data/online/perfect_blocks.bin` と `data/online/perfect_index.bin` をドライブにアップロードします。
共有の設定は変えなくてよいです（非公開のまま）。

それぞれのファイルを開いたときの URL `https://drive.google.com/file/d/<ファイルID>/view` の `<ファイルID>` を控えます。

## 3. GAS のプロジェクトを作る

1. https://script.google.com で「新しいプロジェクト」を作る
2. `Code.gs` の中身を、このフォルダの [Code.gs](Code.gs) で置き換える
3. 「プロジェクトの設定」で「appsscript.json マニフェスト ファイルをエディタで表示する」をオンにし、
   `appsscript.json` を、このフォルダの [appsscript.json](appsscript.json) で置き換える
4. 「プロジェクトの設定」→「スクリプト プロパティ」に次の3つを追加する

   | プロパティ | 値 |
   |---|---|
   | `PERFECT_BLOCKS_ID` | perfect_blocks.bin のファイルID |
   | `PERFECT_INDEX_ID` | perfect_index.bin のファイルID |
   | `PERFECT_COUNT` | perfect_meta.json の count（246803167） |

5. 動作確認: スクリプト プロパティに `TEST_KEY` = `0000243010060897`（初期局面のキー）を足し、
   エディタで `testInitialPosition` を実行する。初回は権限の確認が出るので許可する。
   ログに `[78]`（初期局面は手番側の負け・78手）と出れば正しく読めています。

## 4. Web アプリとして公開する

1. 「デプロイ」→「新しいデプロイ」→ 種類「ウェブアプリ」
2. 「次のユーザーとして実行」= 自分、「アクセスできるユーザー」= 全員
3. 表示された Web アプリの URL（`https://script.google.com/macros/s/.../exec`）を控える

ブラウザで `<URL>?keys=0000243010060897` を開き、`{"values":[78]}` と出れば完成です。

## 5. ブラウザ版に URL を設定する

GitHub のリポジトリの「Settings」→「Secrets and variables」→「Actions」→「Variables」に
`PERFECT_API_URL` = Web アプリの URL を追加し、Actions の「Deploy browser version to GitHub Pages」を
もう一度実行します（main に push しても実行されます）。
対局の設定に「Perfect（完全解析・オンライン）」「指導用AI（完全解析・オンライン）」が出れば完成です。

## 手元で試す（GAS を使わずに）

[tools/gas_local_server.mjs](../tools/gas_local_server.mjs) が、Code.gs を Node.js で動かして同じ API を出します。

```powershell
node tools/gas_local_server.mjs data/online 8787
cd web/frontend; $env:VITE_PERFECT_API = "http://localhost:8787/"; npm run dev:pages
```

## 制限

- 1手ごとに GAS を1回呼ぶので、1手あたり1〜数秒かかります（手元の代わりのサーバーでは約0.06秒）。
- GAS には1日あたりの実行回数や外部への読み込み回数の上限があります。アクセスが多いと止まることがあります。
- 一度引いた局面はブラウザが覚えているので、同じ局面では問い合わせません。
