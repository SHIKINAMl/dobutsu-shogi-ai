# 🦁 Dobutsu Shogi AI Lab

**正解が分かっているゲームで、AIはどこまで正解に迫れるか。**

動物将棋（3×4マスの小さな将棋）のAIを、C++のコアから作ったプロジェクトです。
到達できる全 **246,803,167 局面**を後退解析で解き、その「正解」を物差しにして、
ランダム・評価関数・探索・完全解析までの各AIが、どれだけ正しい手を選べるかを測りました。

出発点は、大学の実験演習「動物将棋AIを作る」で私が作った全探索AIです。
ソースコードを紛失していたため、一から作り直し、全局面の完全解析まで発展させました。
今後、自己対戦で強くなる強化学習AIを加え、同じ物差しで比べる予定です。

*A Dobutsu Shogi AI project in C++20, Python and WebAssembly: a full retrograde analysis of all 246,803,167 reachable positions,
and search agents measured against that perfect solution. Playable in the browser.*

### ▶ [ブラウザで遊ぶ（GitHub Pages）](https://shikinaml.github.io/dobutsu-shogi-ai/)

インストール不要です。AIと対局したり、AI同士の対局を観戦したり、1手ごとに「この手で勝てるか」を確かめたりできます。
完全解析のAIも、サーバーなしでブラウザの中で動きます。

---

## 📖 ドキュメント

| ページ | 内容 |
|---|---|
| [全探索（完全解析）](docs/solver.md) | 局面の表し方と正規化、全局面の列挙、後退解析、戻し手、千日手との関係、結果の確かめ方 |
| [各AIの仕組みと比較](docs/ai.md) | Random / Greedy / Minimax / AlphaBeta / Perfect / 指導用AI の仕組み、評価関数、探索の工夫の効果、正解との一致率 |
| [対局画面と解析機能](docs/gui.md) | 画面の使い方、局面の解析の読み方、**形勢の推移**（グラフの読み方・高さの決め方・悪手の見つけ方） |
| [解析表の圧縮とWeb公開](docs/compression.md) | 2.35GB の表を何も失わずに137MBにした4つの工夫、ブラウザが1手を選ぶ流れ、公開の流れ |
| [アーキテクチャと実装](docs/architecture.md) | C++ コア（ビットボード）、Python・FastAPI、同じ画面を2通りに使うしくみ、WebAssembly、テストと CI |
| [設計書](docs/DESIGN.md) | 開発を始める前に書いた設計（ルールの仕様、強化学習の計画など） |

---

## ✨ ハイライト

- **全局面の完全解析**：到達できる全246,803,167局面を、ノートPC1台で約23分で解析。
  初期局面は「後手必勝・78手」と、先行研究 [1] の結果を再現（[詳しく](docs/solver.md)）
- **正解を物差しにしたAIの比較**：2,000局面で、各AIが完全解析の最善手を選んだ割合を計測（[詳しく](docs/ai.md#比較どれだけ正解の手を選べるか)）
- **探索の工夫の効果を計測**：αβ枝刈り・手の並べ替え・置換表で、深さ7の探索の読む局面数が約1/1,400に（[詳しく](docs/ai.md#探索の工夫で読む局面はどれだけ減るか)）
- **解析表を何も失わずに1/17へ圧縮**：2.35GBの表に最善手まで入れて137MBに。GitHub Pages に置き、サーバーなしで完全解析AIと対局・解析できる（[詳しく](docs/compression.md)）
- **1つのC++コアを Python とブラウザで共用**：pybind11 と WebAssembly で同じコードを使い、画面も1つを2通りに使う（[詳しく](docs/architecture.md)）
- **対局後の振り返り**：完全解析で、対局のどこで勝ち負けが入れ替わったかをグラフと棋譜の印で示す（[詳しく](docs/gui.md#形勢の推移)）

---

## 📊 主な結果

### 完全解析

| 項目 | 値 |
|---|---|
| 局面数（左右反転・先後入れ替えを同一視） | 246,803,167 |
| 手番側の勝ち／負け／どちらも勝ちに持ち込めない | 196,773,087 ／ 47,347,380 ／ 2,682,700 |
| 初期局面 | **後手必勝・78手** |
| 決着までの最長手数 | 173手 |
| 計算時間（ノートPC・1スレッド） | 列挙 363.6秒 ＋ 後退解析 992.8秒 |

### 各AIは、どれだけ正解の手を選べるか

初期局面からランダムに進めた2,000局面（1手で勝てる局面は除く）で、各AIが選んだ手を完全解析と照らし合わせました。

| AI | 設定 | 最善手一致率 | 勝敗を保つ率 |
|---|---|---:|---:|
| Random | — | 29.0% | 32.6% |
| Greedy（1手読み） | — | 43.2% | 66.6% |
| Minimax | 深さ3 | 73.4% | 83.2% |
| AlphaBeta | 深さ6 | **80.8%** | 86.2% |
| 指導用AI | 最善手の確率70% | 83.6% | 85.4% |
| Perfect | — | 100% | 100% |

最善手一致率は「完全解析の最善手を選んだ割合」、勝敗を保つ率は「勝ち（または決着しない）局面で、その結果を失わない手を選んだ割合」です。
探索AIは深く読むほど一致率が上がるとは限りませんでした（深さ4・6・8の比較は [各AIの仕組みと比較](docs/ai.md#比較どれだけ正解の手を選べるか)）。

### 解析表の圧縮

| | 大きさ |
|---|---:|
| 元の解析表（キー＋結果） | 2.35GB |
| 最善手を足したもの | 2.71GB |
| **圧縮版（GitHub Pages に置いているもの）** | **137MB** |

---

## 🚀 動かし方

```powershell
git clone https://github.com/SHIKINAMl/dobutsu-shogi-ai.git
cd dobutsu-shogi-ai
uv sync                      # C++コアのビルドも含む（Visual Studio が必要）
uv run dobutsu-solve         # 完全解析の表を作る（初回のみ・約25分・メモリ約6GB）
cd web/frontend; npm install; npm run build; cd ../..   # 画面をビルド（Node.js が必要）
uv run dobutsu-gui           # http://localhost:8000 を開く
```

必要なもの：Windows 11 / Visual Studio 2022 Build Tools（C++） / Python 3.12 以上 / [uv](https://docs.astral.sh/uv/) / Node.js

AI同士を対局させて成績を見るには、次のようにします。

```powershell
uv run python -m dobutsu.arena alphabeta:depth=6 greedy -n 100
```

ブラウザ版を手元で試すには、圧縮版の表を作ってから、画面を Pages 用にビルドします。

```powershell
uv run dobutsu-online-table    # data/pages/ に圧縮版の表を作る（約4分）
node tools/static_range_server.mjs data/pages 8788
cd web/frontend; $env:VITE_PERFECT_DATA_URL = "http://localhost:8788/resolve/"; npm run dev:pages
```

---

## 📁 ディレクトリ構成

```
core/            C++ コア（局面・合法手・評価関数・探索・後退解析）
  bindings/      Python 用（pybind11）
  wasm/          ブラウザ用（Emscripten）
  tests/         C++ のテスト
python/dobutsu/  AI（agents/）、AI同士の対局（arena）、表の変換、ローカル版のサーバー（web/）
web/frontend/    画面（React + TypeScript + Vite）
tests/           Python のテスト
tools/           計測用スクリプト、手元確認用のサーバー
results/         計測結果・解析ログ
docs/            ドキュメント
hf/              （任意）解析データを Hugging Face で公開するための説明と手順
gas/             （もう1つの方法）Google ドライブ + Apps Script で解析表を引く Web API
```

---

## 📝 ルール

3×4マスの盤で、ライオン・きりん・ぞう・ひよこの4種類の駒を使う小さな将棋です [7]。

- ライオンは全方向、きりんは縦横、ぞうは斜めに1マス、ひよこは前に1マス動ける
- 相手のライオンを取るか、自分のライオンが相手陣の最奥に入って次の相手の手で取られなければ勝ち（トライ）
- 取った駒は持ち駒になり、空いたマスに打てる。ひよこは相手陣の最奥でにわとりに成る（にわとりは前・横・後ろ・斜め前に動ける）
- 千日手：同じ局面が3回目に現れたら、その局面を作った側の負け（授業のルールに合わせた設定。手数の上限はなし）

---

## 🔭 今後

- **強化学習AI**：MCTS・表形式Q学習・DQN・AlphaZero型を、学習用のデスクトップPC（RTX 4070 Ti）で学習し、完全解析と同じ物差しで比べる
- **京都将棋**：5×5マスで、指すたびに駒が裏返る将棋。局面がはるかに多く、全局面の解析は難しい見込み。
  「正解」が分からないゲームで、探索AIと強化学習AIの力関係がどう変わるかを比べる

---

## 📚 参考文献

1. 田中哲朗「『どうぶつしょうぎ』の完全解析」情報処理学会研究報告, Vol.2009-GI-22, No.3, 2009.
2. K. Thompson. "Retrograde Analysis of Certain Endgames." *ICCA Journal*, 9(3):131–139, 1986.
3. D. E. Knuth, R. W. Moore. "An Analysis of Alpha-Beta Pruning." *Artificial Intelligence*, 6(4):293–326, 1975.
4. S. Russell, P. Norvig. *Artificial Intelligence: A Modern Approach*, 4th ed., Pearson, 2020.（第5章 敵対的探索）
5. Chess Programming Wiki（置換表・キラー手・ヒストリー・MVV-LVA・静止探索の各項目）. https://www.chessprogramming.org/
6. J. Schaeffer et al. "Checkers Is Solved." *Science*, 317(5844):1518–1522, 2007.
7. どうぶつしょうぎ（考案: 北尾まどか、デザイン: 藤田麻衣子、日本女子プロ将棋協会, 2008）.

強化学習AI（予定）の参考：R. Coulom, "Efficient Selectivity and Backup Operators in Monte-Carlo Tree Search," *CG 2006*, 2007 ／
V. Mnih et al., "Human-level control through deep reinforcement learning," *Nature*, 518:529–533, 2015 ／
D. Silver et al., "A general reinforcement learning algorithm that masters chess, shogi, and Go through self-play," *Science*, 362(6419):1140–1144, 2018.

### 使用したソフトウェア

C++20 / CMake / [pybind11](https://github.com/pybind/pybind11) / [scikit-build-core](https://github.com/scikit-build/scikit-build-core) /
[Emscripten](https://emscripten.org/) / [FastAPI](https://fastapi.tiangolo.com/) / [React](https://react.dev/) / [Vite](https://vite.dev/) /
[NumPy](https://numpy.org/) / [pytest](https://pytest.org/) / [uv](https://docs.astral.sh/uv/) / GitHub Pages / GitHub Actions
