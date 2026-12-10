# 完全解析の表を Hugging Face に置く手順

ブラウザ版（GitHub Pages）の Perfect / 指導用AIは、Hugging Face のデータセットに置いた表を
ブラウザから直接（HTTP の Range で必要な区画だけ）読みます。サーバーも GAS も要りません。

- 1手につき「今の局面」1つだけを引く（各局面に最善手が入っているため）。約45KBの区画を1回読む
- 一度読んだ区画はブラウザが覚えているので、同じあたりの局面は読み直さない
- 実測（Pages から Hugging Face）: 転送先の URL を直接使うと1回 約0.13秒

## 1. 表を direct 形式に変換する（手元で）

```powershell
uv run dobutsu-solve           # 表がまだなければ（約25分）
uv run dobutsu-online-table    # data/hf/ に3つのファイルができる（最善手の計算に約3分）
```

## 2. データセットを作ってアップロードする

1. https://huggingface.co にログインし、「New Dataset」で `dobutsu-shogi-perfect` を作る（Public）
2. `hf/README.md`（データセットの説明）を `data/hf/README.md` にコピーする。
   ライセンスを決めたら、先頭の `---` の中に `license: ...` を足す
3. アップロードする（2.7GB。Hugging Face の CLI を使う）

```powershell
copy hf\README.md data\hf\README.md
uvx --from huggingface_hub hf auth login
uvx --from huggingface_hub hf upload <ユーザー名>/dobutsu-shogi-perfect data/hf . --repo-type dataset
```

ログインでは、Hugging Face の「Settings」→「Access Tokens」で作った書き込み用のトークンを貼り付けます。

## 3. 読めるか確かめる

ブラウザで次の URL を開き、`perfect_meta.json` の中身が出れば置けています。

```
https://huggingface.co/datasets/<ユーザー名>/dobutsu-shogi-perfect/resolve/main/perfect_meta.json
```

## 4. ブラウザ版に設定する

GitHub のリポジトリの「Settings」→「Secrets and variables」→「Actions」→「Variables」に、次を追加します。

| 名前 | 値 |
|---|---|
| `PERFECT_DATA_URL` | `https://huggingface.co/datasets/<ユーザー名>/dobutsu-shogi-perfect/resolve/main/` |

そのあと Actions の「Deploy browser version to GitHub Pages」をもう一度実行します。
対局の設定に「Perfect（完全解析・オンライン）」「指導用AI（完全解析・オンライン）」が出れば完成です。

## 手元で試す（Hugging Face を使わずに）

[tools/static_range_server.mjs](../tools/static_range_server.mjs) が、Hugging Face と同じように
Range・CORS・転送（302）に対応して `data/hf/` を配ります。

```powershell
node tools/static_range_server.mjs data/hf 8788
cd web/frontend; $env:VITE_PERFECT_DATA_URL = "http://localhost:8788/resolve/"; npm run dev:pages
```
