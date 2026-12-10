# 完全解析データを Hugging Face で公開する手順（任意）

ブラウザ版（GitHub Pages）は、圧縮版の表（約150MB）を GitHub Actions の中で作ってサイトに入れるので、
**Hugging Face は使いません**（[.github/workflows/pages.yml](../.github/workflows/pages.yml)）。

ここにあるのは、解析結果を「データセット」として公開するための手順です。
圧縮していない direct 形式（2.71GB、各局面のキー・結果・最善手の番号を固定長で並べたもの）を置くので、
ほかの言語やツールからでも、説明（[hf/README.md](README.md)）だけを見て読めます。

## 1. 表を direct 形式に変換する

```powershell
uv run dobutsu-solve                          # 表がまだなければ（約25分）
uv run dobutsu-online-table --format direct   # data/hf/ に3つのファイルができる（約3分）
```

## 2. データセットを作ってアップロードする

1. https://huggingface.co にログインし、「New Dataset」でデータセットを作る（Public）
2. `hf/README.md`（データセットの説明）を `data/hf/README.md` にコピーする。
   ライセンスを決めたら、先頭の `---` の中に `license: ...` を足す
3. アップロードする（2.7GB）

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
