# アーキテクチャと実装

[← README に戻る](../README.md#-ドキュメント読む順番) ／ 前：[Windows のアプリ版](app.md) ／ 次：[使っている技術とサービス](tech_stack.md)

1つの C++ コア（ルール・評価関数・探索・完全解析など、計算の中心部分）を、Python（ローカル版・解析・計測）とブラウザ（WebAssembly）の両方から使う構成です。
使っている技術それぞれの説明は [使っている技術とサービス](tech_stack.md) にあります。
画面は React（画面を部品の組み合わせで作るライブラリ）で1つだけ作り、AIの呼び先（サーバーか、ブラウザ内か）だけを切り替えて2通りに使います。

```mermaid
flowchart TB
  UI["画面（React + TypeScript）<br/>対局・観戦・解析・形勢の推移"]
  subgraph local["ローカル版"]
    API["FastAPI（Python）<br/>agents: 全AIを共通の形で扱う / arena: AI同士の対局"]
    PY["pybind11"]
    TABLE[("解析表 2.35GB")]
  end
  subgraph pages["ブラウザ版（GitHub Pages）"]
    WK["Web Worker ×2"]
    WASM["WebAssembly（Emscripten）"]
    HF[("圧縮した解析表 137MB<br/>HTTP の範囲指定で読む")]
  end
  CORE["C++20 コア（同じソース）<br/>ビットボード・合法手・千日手・評価関数・AlphaBeta・後退解析"]
  UI -- "REST / WebSocket" --> API
  UI --> WK
  API --> PY --> CORE
  API --> TABLE
  WK --> WASM --> CORE
  WK --> HF
```

## C++ コア（[core/](../core/)）

| ファイル | 中身 |
|---|---|
| [position.hpp](../core/include/dobutsu/position.hpp) / [position.cpp](../core/src/position.cpp) | 盤面・合法手の生成・指す・勝敗判定・局面キー |
| [game.hpp](../core/include/dobutsu/game.hpp) / [game.cpp](../core/src/game.cpp) | 対局の履歴と千日手の判定 |
| [eval.hpp](../core/include/dobutsu/eval.hpp) / [eval.cpp](../core/src/eval.cpp) | 評価関数、圧縮版の表で使う手の並べ方（`table_move_order`） |
| [search.hpp](../core/include/dobutsu/search.hpp) / [search.cpp](../core/src/search.cpp) | Minimax / AlphaBeta（反復深化・置換表・手の並べ替え・静止探索） |
| [solver.hpp](../core/include/dobutsu/solver.hpp) / [solver.cpp](../core/src/solver.cpp) | 全局面の列挙と後退解析、解析表の読み書き、最善手の計算 |
| [rl/mcts.hpp](../core/include/rl/mcts.hpp) | AlphaZero型の MCTS（動物将棋・京都将棋で共通のテンプレート。[強化学習AI](alphazero.md#c-版の-mcts)） |

### ビットボード

ビットボードは、盤のマスを整数のビット1つずつに対応させ、盤全体をまとめて計算する方法です。
12マスを16ビット整数の下位12ビットで表します（マス番号 = 行×3＋列、A1=0 … C4=11）。
駒ごとの「動けるマス」は前もって表にしておき、「手番側の駒が利いているマス」や合法手をビット演算で求めます。

- 動物将棋には王手の概念がないので、ルール上動ける手はすべて合法手です（合法手は多くても50程度なので固定長の配列に入れる）
- 勝敗は局面だけで決まります：手番側のライオンがいなければ相手の勝ち（キャッチ）、手番側のライオンが相手陣の最奥にいれば手番側の勝ち（相手が取れなかったトライ）
- 千日手は手順に依存するので、局面ではなく対局（`Game`）の履歴で判定します

### 手の番号

指し手は「移動元 × 12 ＋ 移動先」の番号で表します（移動元 12〜14 は持ち駒を打つ手）。全部で180通りです。
強化学習でニューラルネットワークの出力に対応させることを考えて、この形にしています。

## Python（[python/dobutsu/](../python/dobutsu/)）

C++ コアを pybind11（C++ の関数を Python から呼べるようにするライブラリ）で `dobutsu._core` として公開し、scikit-build-core と uv（Python のパッケージ管理の道具）でビルドします（`uv sync` で C++ のビルドまで済む）。
ビルドの中で何が起きているかは [ビルドの仕組み](build.md) に詳しく書いています。

| ファイル | 中身 |
|---|---|
| [agents/](../python/dobutsu/agents/) | 全AIを共通の `select_move(game)` で扱う。対局画面用の説明・設定項目の一覧も持つ（強化学習AI `alphazero` は C++ の推論で動き、PyTorch 不要） |
| [arena.py](../python/dobutsu/arena.py) | AI同士の対局と対戦成績 |
| [perfect.py](../python/dobutsu/perfect.py) | 解析表の読み込みと、手の良さの順位付け |
| [solve.py](../python/dobutsu/solve.py) | 完全解析のコマンド（`uv run dobutsu-solve`） |
| [compact_table.py](../python/dobutsu/compact_table.py) / [online_table.py](../python/dobutsu/online_table.py) | ブラウザ版用の表の変換（`uv run dobutsu-online-table`） |
| [web/](../python/dobutsu/web/) | ローカル版のサーバー（`uv run dobutsu-gui`） |
| [rl/](../python/dobutsu/rl/) | 強化学習（ネットワーク・自己対戦・学習・評価。[強化学習AI](alphazero.md)） |

### ローカル版のサーバー

FastAPI（Python で Web のサーバーを作るライブラリ）で、REST（URL ごとに決まった操作をする、ふつうの Web の呼び出し）と WebSocket（つないだままにして、サーバーから画面へ随時知らせる通信）を提供します。

| API | 内容 |
|---|---|
| `GET /api/agents` | AI の一覧（説明・パラメータ・使えるか） |
| `POST /api/games` | 新しい対局 |
| `POST /api/games/{id}/moves` | 人が指す |
| `POST /api/games/{id}/undo` | 待った |
| `POST /api/games/{id}/players` | 対局者を変えて続ける |
| `POST /api/games/{id}/pause` | AI同士の対局の一時停止・再開 |
| `GET /api/games/{id}/analysis` | 局面の解析（完全解析＋AlphaBeta） |
| `GET /api/games/{id}/review` | 形勢の推移と悪手 |
| `WS /ws/games/{id}` | 対局の状態を送る（AI が指すたびに画面を更新） |

AI の思考は別スレッド（並行して動く別の処理の流れ）で動かし、指すたびに WebSocket で画面へ送ります。
解析表（2.35GB）は起動後にバックグラウンドで読み込み、読み込み中も対局はできます。

## 画面（[web/frontend/](../web/frontend/)）

React + TypeScript + Vite で作っています。

### 同じ画面を2通りに使う

画面のコードは、`@backend` という名前で「AIの呼び先」を読み込みます。ビルドの設定で中身を差し替えます。

| ビルド | `@backend` の中身 | 出力先 |
|---|---|---|
| `npm run build`（ローカル版） | [server.ts](../web/frontend/src/backend/server.ts)：FastAPI を呼ぶ | Python のパッケージの中（サーバーが配る） |
| `npm run build:pages`（ブラウザ版） | [browser.ts](../web/frontend/src/backend/browser.ts)：同じ関数を WebAssembly で実装 | `dist-pages/`（GitHub Pages に置く） |

どちらも同じ関数（対局の開始、指す、待った、解析、形勢の推移など）を持つので、画面側は呼び先を意識しません。

### ブラウザ版のエンジン

C++ コアを Emscripten で WebAssembly にしています（[core/wasm/wasm_api.cpp](../core/wasm/wasm_api.cpp)、1ファイル約220KB）。

- Web Worker を2つ使います。1つは AI の思考用、もう1つは状態の計算と解析用です。AI が考えている間も、画面と解析は止まりません
- 完全解析の表は、圧縮版から必要な区画だけを読みます（[解析表の圧縮とWeb公開](compression.md)）
- 強化学習AIは、学習したネットの重み（動物将棋は [models/alphazero_dobutsu.bin](../models/alphazero_dobutsu.bin) 約1MB、京都将棋は [models/alphazero_kyoto.bin](../models/alphazero_kyoto.bin) 約2.2MB）を初めて使うときに読み込み、C++ の推論（[core/include/rl/net.hpp](../core/include/rl/net.hpp)）と MCTS で手を選びます（[強化学習AI：ブラウザで動かす](alphazero.md#ブラウザで動かす)）

## テストと CI

CI（継続的インテグレーション）は、変更のたびに自動でビルドやテストをする仕組みです。

| 対象 | 内容 |
|---|---|
| C++（[core/tests/](../core/tests/)） | 動物将棋 9,889チェック・京都将棋 71チェック。合法手の数を素朴な実装と照合する perft、局面キー、千日手、探索、後退解析など |
| Python（[tests/](../tests/)） | 95件。各AI、完全解析（小さな開始局面で解いた表）、サーバーの API、ブラウザ版用の表の形式、京都将棋、強化学習の部品（C++ の MCTS が Python の参照実装と一致すること、C++ の推論が PyTorch と一致することを含む） |
| ブラウザ版 | 手元のプレビューと公開ページで、Perfect 同士が78手で後手勝ちになることを確認 |

GitHub Actions（[.github/workflows/pages.yml](../.github/workflows/pages.yml)）は、main ブランチ（公開に使う本流）に変更が送られる（push）たびに、次を行います。

1. 解析表の作り方が変わっていれば、全局面を解析して圧縮版を作る（変わっていなければキャッシュを使う）
2. C++ コアを WebAssembly にビルドする
3. 画面をビルドし、圧縮版の表と一緒に GitHub Pages に公開する

## 設計メモ

全体の方針・ルールの決めごと・これからの計画は [設計メモ](DESIGN.md) にまとめています。
