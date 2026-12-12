# 使っている技術とサービス

[← README に戻る](../README.md)

このプロジェクトが「何で」「どうやって」できているかを、外から来た人や後輩が追えるようにまとめたページです。
技術ごとに **それは何か → 中でどう動いているか → このプロジェクトでどう使っているか** の順で書きます。
詳しい話は、各節の最後のリンク先にあります。

- [全体の地図](#全体の地図)
- [C++ とビルドの道具](#c-とビルドの道具)：C++20 / CMake / Ninja / コンパイラ（MSVC・GCC・MinGW）
- [C++ と Python をつなぐ](#c-と-python-をつなぐ)：pybind11 / scikit-build-core / uv
- [Python のライブラリ](#python-のライブラリ)：numpy / pytest / FastAPI・uvicorn
- [機械学習と GPU](#機械学習と-gpu)：PyTorch / CUDA / cuDNN / CUDA Graphs
- [画面とブラウザ](#画面とブラウザ)：React / TypeScript / Vite / Emscripten・WebAssembly / Web Worker / HTTP の範囲指定
- [公開とサービス](#公開とサービス)：Git・GitHub / GitHub Actions / GitHub Pages
- [ドキュメント](#ドキュメント)：Markdown / Mermaid / SVG

---

## 全体の地図

```mermaid
flowchart LR
  subgraph cpp["C++20（core/）"]
    RULE["ルール・探索・完全解析"]
    MCTS["AlphaZero型の MCTS"]
  end
  subgraph py["Python（python/dobutsu/）"]
    AG["AI・対局・評価"]
    RL["強化学習<br/>PyTorch"]
    SV["FastAPI サーバー"]
  end
  GPU[("GPU<br/>CUDA")]
  subgraph web["ブラウザ"]
    UI["React 画面"]
    WASM["WebAssembly"]
  end
  RULE -- pybind11 --> AG
  MCTS -- pybind11 --> RL
  RL -- "CUDA Graphs" --> GPU
  AG --> SV -- "REST / WebSocket" --> UI
  RULE -- Emscripten --> WASM --> UI
```

| 層 | 使っている技術 | 役割 |
|---|---|---|
| ルールと探索 | C++20 | 速さが要る部分（合法手の生成・探索・全局面の解析・MCTS） |
| ビルド | CMake・Ninja・GCC（MinGW）/ MSVC | C++ をコンパイルして、Python のモジュールと WebAssembly を作る |
| 橋渡し | pybind11・scikit-build-core・uv | C++ を Python から呼べるようにし、`uv sync` 1回でビルドまで済ませる |
| AI と評価 | Python・numpy・pytest | AI の共通の形、対局、正解との比較、テスト |
| 強化学習 | PyTorch・CUDA・cuDNN | ニューラルネットの学習と推論を GPU で行う |
| ローカル版の画面 | FastAPI・uvicorn・React・TypeScript・Vite | サーバーが AI を動かし、ブラウザの画面に送る |
| ブラウザ版 | Emscripten（WebAssembly）・Web Worker | 同じ C++ をブラウザの中で動かす（サーバー不要） |
| 公開 | GitHub・GitHub Actions・GitHub Pages | push するとビルドして、Web に公開する |

---

## C++ とビルドの道具

### C++20

**何か**：速いプログラムを書くための言語。C++20 は 2020 年版の規格です。

**中の仕組み**：ソースコードを、前もって CPU の命令（機械語）に変換（コンパイル）してから動かします。
Python のように1行ずつ解釈しながら動かす言語より、同じ処理が数十〜数百倍速くなります。
メモリの置き方（配列にすき間なく並べるなど）を自分で決められるので、CPU のキャッシュに乗りやすい作りにできます。

**このプロジェクトでは**：ルール（合法手の生成・勝敗判定）、探索AI（AlphaBeta）、全局面の後退解析、
AlphaZero型の MCTS を C++ で書いています。C++20 の機能では、`std::popcount`（ビットの数を数える）、
`constexpr`（コンパイル時に計算しておく）、`operator==` の自動生成（`= default`）などを使っています。

→ [アーキテクチャと実装](architecture.md#c-コアcore)

### CMake

**何か**：C++ の「ビルドの手順書」を書くための道具。

**中の仕組み**：`CMakeLists.txt` に「どのファイルから何を作るか」を書くと、CMake がそれを読んで、
実際にコンパイルを行う道具（Ninja・make・Visual Studio など）向けの手順書を生成します。
CMake 自身はコンパイルしません。「手順書を作る手順書」です。こうすると、同じ `CMakeLists.txt` から
Windows・Linux・ブラウザ（Emscripten）向けのビルドを作り分けられます。

**このプロジェクトでは**：[CMakeLists.txt](../CMakeLists.txt) に、C++ コアの静的ライブラリ、C++ のテスト、
Python モジュール（`_core`）、WebAssembly の4つを書いています。どれを作るかは、
「Python のパッケージとしてビルドしているか（`SKBUILD`）」「Emscripten か」で切り替えます。

→ [ビルドの仕組み](build.md)

### Ninja

**何か**：とても速い「ビルドの実行係」。CMake が作った手順書を読んで、コンパイラを呼び出します。

**中の仕組み**：ファイルどうしの依存関係（このファイルが変わったら、あれを作り直す）をグラフとして持ち、
変わった部分だけを、CPU のコア数だけ並列に作り直します。手順書は機械が読む前提の単純な形式なので、読み込みも速いです。

**このプロジェクトでは**：この PC では Windows 標準の make 系の道具（`mingw32-make`）が、
**日本語を含むフォルダ名**（`ドキュメント`）を正しく扱えずにビルドが失敗しました。Ninja は UTF-8 のパスを正しく扱えるので、Ninja を使っています。

→ [ビルドの仕組み：日本語のパスと Ninja](build.md#日本語のパスと-ninja)

### コンパイラ（MSVC・GCC・MinGW）

**何か**：C++ のソースを機械語に変換するプログラム。Windows では Microsoft の **MSVC**（Visual Studio に付属）、
Linux では **GCC** が標準的です。**MinGW-w64** は、GCC を Windows で使えるようにしたものです。

**中の仕組み**：コンパイラは、ソースを解析して最適化（使われない計算を消す、ループを展開するなど）をしてから機械語を出します。
できた部品（オブジェクトファイル）を「リンカ」が1つにまとめて、実行ファイルや DLL（`.pyd` は Python 用の DLL）にします。
GCC で作ったものは、実行時に GCC の部品（`libstdc++-6.dll` など）を必要とします。

**このプロジェクトでは**：本来は MSVC を想定していますが、学習用の PC には Visual Studio の C++ ツールが入っていなかったので、
MinGW の GCC 14 でビルドしています。そのままだと GCC の部品の DLL が見つからずに読み込みに失敗したので、
それらを `.pyd` の中に取り込む **静的リンク**（`-static`）にしています。GitHub Actions（Linux）では GCC、ブラウザ版では Emscripten（中身は Clang）を使います。

→ [ビルドの仕組み：MinGW でのビルド](build.md#mingw-でのビルド)

---

## C++ と Python をつなぐ

### pybind11

**何か**：C++ の関数やクラスを、Python から普通のモジュールとして呼べるようにするライブラリ。

**中の仕組み**：Python は C 言語で書かれていて、「C の関数で Python のモジュールを作る」ための決まった手順（C API）があります。
pybind11 は、C++ のテンプレートという仕組みで、その面倒な手順を自動で書いてくれます。
たとえば `.def("legal_moves", ...)` と書くと、「Python の引数を C++ の型に変換 → C++ の関数を呼ぶ → 戻り値を Python の型に変換」
という橋渡しのコードが、コンパイル時に作られます。`std::vector` ↔ `list`、`uint64_t` ↔ `int` などの変換も自動です。
numpy の配列は、コピーせずに C++ からメモリを直接読み書きできます。

**このプロジェクトでは**：[core/bindings/module.cpp](../core/bindings/module.cpp) で、局面・指し手・対局・探索・完全解析の表を、
[core/bindings/rl_bindings.hpp](../core/bindings/rl_bindings.hpp) で強化学習用の MCTS を公開しています。
MCTS の重い処理の間は **GIL**（Python が一度に1つのスレッドしか動かさないためのロック）を外して、C++ のスレッドを使えるようにしています。

→ [ビルドの仕組み：pybind11 の中身](build.md#pybind11-の中身)

### scikit-build-core

**何か**：CMake で作る C++ の部品を、Python のパッケージ（wheel）にするためのビルドの仕組み。

**中の仕組み**：Python のパッケージは、`pyproject.toml` の `[build-system]` に書いた「ビルドバックエンド」が作ります（PEP 517 という決まり）。
scikit-build-core はそのバックエンドの1つで、頼まれると CMake を呼んで C++ をビルドし、できた `.pyd` と Python のファイルを1つのパッケージにまとめます。
**編集可能インストール**（editable install）では、Python のファイルはリポジトリのものをそのまま使い、C++ の部分だけをインストール先に置きます。

**このプロジェクトでは**：`uv sync` すると、裏で scikit-build-core が CMake を呼び、C++ をビルドします。

→ [ビルドの仕組み：uv sync で起きること](build.md#uv-sync-で起きること)

### uv

**何か**：Python の「パッケージ管理」と「仮想環境」をまとめて扱う道具（Rust 製で、pip よりずっと速い）。

**中の仕組み**：`pyproject.toml` に書いた依存関係（「fastapi 0.115 以上」など）から、矛盾しない版の組み合わせを解いて
`uv.lock` に書き出します（ロックファイル）。`uv sync` は、ロックファイルどおりの版をプロジェクト専用の仮想環境（`.venv`）に入れます。
こうすると、どの PC でも同じ版の組み合わせで動きます。依存関係は「グループ」に分けられ、
必要なときだけ入れられます（このプロジェクトの `dev` と `rl`）。

**このプロジェクトでは**：PyTorch は GPU 版（CUDA 13.0 向け）を使うため、PyTorch の配布サーバー
（`https://download.pytorch.org/whl/cu130`）から取るように `[tool.uv.index]` で指定しています。

```toml
[dependency-groups]
rl = ["numpy>=2", "torch>=2.9"]

[tool.uv.sources]
torch = { index = "pytorch-cuda" }

[[tool.uv.index]]
name = "pytorch-cuda"
url = "https://download.pytorch.org/whl/cu130"
explicit = true   # torch 以外はここから取らない
```

→ [ビルドの仕組み：uv と PyTorch の GPU 版](build.md#uv-と-pytorch-の-gpu-版)

---

## Python のライブラリ

### numpy

**何か**：数値の配列を高速に扱うライブラリ。

**中の仕組み**：Python の `list` は、要素1つ1つが別々の Python オブジェクトで、足し算1回ごとに型を調べます。
numpy の配列は、同じ型の数値をメモリにすき間なく並べて持ち、計算は C で書かれた関数がまとめて行うので、何十倍も速くなります。
C++ や PyTorch とも、メモリをそのまま受け渡しできます。

**このプロジェクトでは**：ネットの入力（局面を数値の平面にしたもの）、学習データのリプレイバッファ、評価の集計に使っています。

### pytest

**何か**：Python のテストの道具。

**中の仕組み**：`test_` で始まる関数を自動で見つけて実行し、`assert` が成り立たなければ失敗として報告します。
`parametrize` で同じテストを動物将棋と京都将棋の両方で動かす、といったことができます。

**このプロジェクトでは**：[tests/](../tests/) にあるテスト（C++ のテストは別に `core/tests/`）。強化学習では、C++ の MCTS と Python の参照実装に同じ評価関数を与えて、
**訪問回数が1つ残らず一致する**ことを確かめています（[AlphaZero型：C++ 版の正しさの確かめ方](alphazero.md#c-版の正しさの確かめ方)）。

### FastAPI・uvicorn

**何か**：FastAPI は Python で Web の API を作るライブラリ、uvicorn はそれを動かす Web サーバー。

**中の仕組み**：関数に `@app.get("/api/agents")` のような印を付けると、その URL に来たリクエストでその関数が呼ばれます。
引数の型ヒントから、入力の検査や JSON への変換を自動で行います。WebSocket（つなぎっぱなしで、サーバーからも送れる通信）も扱えます。
uvicorn は ASGI という決まりに沿ったサーバーで、たくさんの接続を少ないスレッドでさばきます。

**このプロジェクトでは**：ローカル版の対局サーバー（`uv run dobutsu-gui`）。AI が指すたびに WebSocket で画面に送ります。

→ [アーキテクチャと実装：ローカル版のサーバー](architecture.md#ローカル版のサーバー)

---

## 機械学習と GPU

### PyTorch

**何か**：ニューラルネットワークを作って学習させるためのライブラリ。

**中の仕組み**：
- **テンソル**：numpy の配列に似た多次元配列で、CPU と GPU のどちらにも置けます
- **自動微分**：計算をすると、その計算の「経路」を記録しておき、`loss.backward()` で経路を逆にたどって、
  すべての重みについて「損失をどれだけ変えるか」（勾配）を自動で計算します
- **オプティマイザ**：勾配を使って重みを少しずつ動かします（このプロジェクトでは AdamW）
- Python から命令を出すと、裏で C++ と CUDA で書かれた計算が動きます

**このプロジェクトでは**：方策・価値ネットワーク（小さな ResNet）の定義・学習・推論。GPU 版（`2.14.1+cu130`）を使っています。

→ [AlphaZero型](alphazero.md)、[GPU と高速化](performance.md)

### CUDA

**何か**：NVIDIA の GPU で計算をするための仕組み（言語の拡張・ドライバ・ライブラリ）。

**中の仕組み**：GPU は、単純な計算をする小さなコアを何千個も持っていて、同じ計算をたくさんのデータに一斉に行うのが得意です
（RTX 4070 Ti は 7,680 個）。CPU が GPU に「この計算（**カーネル**）をこのデータで実行して」と1つずつ命令を送ります。
命令を送るのには毎回、数〜数十マイクロ秒の手間がかかります。データは CPU のメモリと GPU のメモリの間でコピーする必要があります。

**このプロジェクトでは**：学習用 PC の RTX 4070 Ti（メモリ 12GB）で、ネットの学習と、自己対戦中の局面の評価を行います。

→ [GPU と高速化：GPU の中で何が起きているか](performance.md#gpu-の中で何が起きているか)

### cuDNN

**何か**：NVIDIA の、ニューラルネット用の計算（畳み込みなど）を速く行うライブラリ。

**中の仕組み**：畳み込みには計算のやり方（アルゴリズム）がいくつもあり、入力の大きさによって速いものが違います。
PyTorch で `torch.backends.cudnn.benchmark = True` にすると、最初に何通りか試して、いちばん速いものを使い続けます。

**このプロジェクトでは**：PyTorch の畳み込み層の中で使われています。

### CUDA Graphs

**何か**：GPU への命令の列を「録画」しておき、1回の命令で「再生」する仕組み。

**中の仕組み**：ネットを1回計算するには、数十個のカーネルを順に送る必要があります。小さなネットでは、
**計算そのものより、命令を送る手間のほうが大きく**なります。CUDA Graphs では、決まった大きさの入力についての命令の列を一度記録し、
次からは記録全体を1回で GPU に渡します。入力は、記録したときと同じメモリに書き込んでから再生します。

**このプロジェクトでは**：自己対戦中のネットの呼び出しに使い、1回あたりの時間を 4.1ms から 1.0ms（256局面のとき）に縮めました。

→ [GPU と高速化：CUDA Graphs](performance.md#4-cuda-graphs命令を録画して再生する)

---

## 画面とブラウザ

### React・TypeScript・Vite

**何か**：React は画面を部品（コンポーネント）の組み合わせで作るライブラリ、TypeScript は JavaScript に型を付けた言語、
Vite は開発用サーバーとビルドの道具です。

**中の仕組み**：React では「今の状態なら、画面はこうなる」という関数を書きます。状態が変わると React が関数を呼び直し、
前の結果との差分だけを実際の画面に反映します。TypeScript は、型の間違いをブラウザで動かす前に見つけ、最後は JavaScript に変換されます。
Vite は、開発中はファイルを保存するとすぐ画面に反映し、公開用には全ファイルを小さくまとめます。

**このプロジェクトでは**：対局・観戦・解析・形勢の推移の画面。同じ画面のコードを、ローカル版（サーバーを呼ぶ）と
ブラウザ版（WebAssembly を呼ぶ）の2通りにビルドします。

→ [アーキテクチャと実装：同じ画面を2通りに使う](architecture.md#同じ画面を2通りに使う)、[対局画面と解析機能](gui.md)

### Emscripten・WebAssembly

**何か**：WebAssembly（wasm）は、ブラウザで動く「機械語に近い」形式のプログラム。Emscripten は C++ を wasm に変換するコンパイラです。

**中の仕組み**：wasm は、ブラウザが読み込むと手元の CPU の命令に変換して動かすので、JavaScript よりも速く、C++ に近い速さが出ます。
Emscripten は Clang（C++ コンパイラ）で wasm を作り、JavaScript から呼ぶための橋渡し（embind）も作ります。

**このプロジェクトでは**：C++ のコア（ルール・探索・完全解析の表の読み方）をそのまま wasm にして、ブラウザ版で動かしています（約220KB）。

### Web Worker・HTTP の範囲指定

**何か**：Web Worker は、ブラウザで画面とは別のスレッドで JavaScript を動かす仕組み。
HTTP の範囲指定（Range リクエスト）は、ファイルの一部分だけを取り寄せる仕組みです。

**このプロジェクトでは**：AI の思考を Worker で動かして、考えている間も画面が固まらないようにしています。
完全解析の表（圧縮して137MB）は全部は読まず、今の局面に必要な区画だけを範囲指定で取り寄せます。

→ [解析表の圧縮とWeb公開](compression.md)

---

## 公開とサービス

### Git・GitHub

**何か**：Git はファイルの変更の履歴を記録する道具、GitHub は Git のリポジトリを置いて共有する Web サービスです。

**中の仕組み**：Git は、ある時点のファイルの状態を「コミット」として保存し、コミットどうしを親子関係でつなぎます。
ファイルの中身はハッシュ値（SHA-1）を名前にして保存するので、同じ中身は1回しか保存されません。

**このプロジェクトでは**：ソースコードとドキュメントを管理しています。大きな生成物（完全解析の表 2.35GB、学習したネット）は
Git に入れず、`.gitignore` で除いています（表は作り直せる、ネットは `runs/` に置く）。

### GitHub Actions

**何か**：GitHub に push したときなどに、GitHub のサーバー上で決めた手順を自動で実行するサービス（CI/CD）。

**中の仕組み**：`.github/workflows/*.yml` に「いつ」「どの OS で」「何をするか」を書きます。実行のたびに新しい仮想マシンが用意され、
手順が終わると捨てられます。前回の結果を残したいときは **キャッシュ**（キーが同じなら前回のファイルを戻す）を使います。

**このプロジェクトでは**：main に push すると、[pages.yml](../.github/workflows/pages.yml) が
完全解析（約25分）→ 表の圧縮 → C++ を wasm にビルド → 画面をビルド → GitHub Pages に公開、を行います。
完全解析の表は、C++ のコア（`core/` 以下）や変換ツールが変わらない限りキャッシュを使います。

### GitHub Pages

**何か**：リポジトリのファイルを、そのまま Web サイトとして無料で公開するサービス。

**中の仕組み**：置けるのは HTML・JavaScript・画像などの「静的なファイル」だけで、サーバー側でプログラムは動きません。
そのため、AI はすべてブラウザの中（wasm）で動かしています。HTTP の範囲指定には対応しているので、大きな表の一部だけを読めます。

**このプロジェクトでは**：[ブラウザ版](https://shikinaml.github.io/dobutsu-shogi-ai/) を公開しています。

---

## ドキュメント

- **Markdown**：`#` で見出し、`|` で表を書く、簡単な書式の文章。GitHub がきれいに表示します
- **Mermaid**：` ```mermaid ` の中に `A --> B` のように書くと、GitHub が図にして表示します（構成図や流れ図）
- **SVG**：線や文字で描く画像の形式。[tools/doc_figures.py](../tools/doc_figures.py) で、局面のビットの並びなどの図を作っています

この「技術の解説」ページは、新しい技術を使うたびに書き足していきます。
