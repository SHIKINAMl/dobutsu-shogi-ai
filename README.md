# 🦁 Dobutsu Shogi AI Lab

**正解が分かっているゲームで、AIはどこまで正解に迫れるか。**

動物将棋（3×4マスの小さな将棋）のAIを、C++のコアから作ったプロジェクトです。
初期局面から到達できる全 **246,803,167 局面** の勝ち負けをすべて求め（完全解析）、その「正解」を物差しにして、
でたらめに指すAIから、先を読む探索AI、完全解析の表を引くAIまで、各AIがどれだけ正しい手を選べるかを測りました。

出発点は、以前に作った動物将棋の完全解析AIです。
ソースコードを紛失していたため、一から作り直しました。
さらに、自分自身と対局をくり返すだけで強くなる強化学習AI（囲碁・将棋で知られる AlphaZero と同じ型。以下、AlphaZero型）と、
完全解析の手をまねてから自己対戦で鍛える AI（囲碁の AlphaGo と同じ順番。以下、AlphaGo型）を加え、同じ物差しで比べています。
完全解析のない京都将棋でも同じ仕組みで学習し、探索AIに勝ち越しています。

### ▶ [ブラウザで遊ぶ（GitHub Pages）](https://shikinaml.github.io/dobutsu-shogi-ai/)

インストール不要です。AIと対局したり、AI同士の対局を観戦したり、1手ごとに「この手で勝てるか」を確かめたりできます。
完全解析のAIも、強化学習AI（AlphaZero型は動物将棋・京都将棋、AlphaGo型は動物将棋）も、サーバーなしでブラウザの中で動きます。

### ▶ [Windows のアプリ版をダウンロード（GitHub Releases）](https://github.com/SHIKINAMl/dobutsu-shogi-ai/releases)

Python などを入れずに、Windows で動きます。zip を展開して `DobutsuShogiAI.exe` をダブルクリックすると、インターネットなしで対局・解析できます（[Windows のアプリ版](docs/app.md)）。
完全解析の表（圧縮版）と学習した AI の重みも、同じページから単独でダウンロードできます。

---

## 📖 ドキュメント

| ページ | 内容 |
|---|---|
| [完全解析](docs/solver.md) | 局面の表し方と正規化、全局面の列挙、後退解析、戻し手、千日手との関係、結果の確かめ方 |
| [各AIの仕組みと比較](docs/ai.md) | ランダム / 1手読み / Minimax / AlphaBeta / Perfect / 手加減AI の仕組み、評価関数、探索の工夫の効果、正解との一致率 |
| [対局画面と解析機能](docs/gui.md) | 画面の使い方、局面の解析の読み方、**形勢の推移**（グラフの読み方・高さの決め方・悪手の見つけ方） |
| [解析表の圧縮とWeb公開](docs/compression.md) | 2.35GB の表を何も失わずに137MBにした4つの工夫、ブラウザが1手を選ぶ流れ、公開の流れ |
| [アーキテクチャと実装](docs/architecture.md) | C++ コア（ビットボード）、Python・FastAPI、同じ画面を2通りに使うしくみ、WebAssembly、テストと CI |
| [京都将棋](docs/kyoto.md) | 京都将棋のルールエンジン、探索AI、対局画面、強化学習（AlphaZero型）の結果 |
| [探索AIの仕組み](docs/search.md) | ゲーム木、Minimax、αβ法（例つき）、反復深化・置換表・手の並べ替え・静止探索、**評価関数の点数とその根拠**、もとの MCTS（UCT）と AlphaZero の MCTS の違い、AlphaBeta と MCTS の比べ |
| [強さの測り方（京都将棋）](docs/strength.md) | 正解のない京都将棋で強さを測る道具：決まった相手との100局、Elo とその幅、時間をそろえた対局、負けた対局の原因の分け方と、今の AI の結果 |
| [ニューラルネットワークと強化学習の基礎](docs/nn_basics.md) | ニューロン・層・活性化関数、損失関数と勾配降下法・誤差逆伝播、畳み込み・BatchNorm・残差ブロック、このプロジェクトのネットのパラメータの内訳、強化学習の考え方と AlphaZero の位置づけ、学ぶための本・動画・サイト |
| [Windows のアプリ版](docs/app.md) | 中身、完全解析の表の圧縮版を Python から元の表と同じ使い方で引く方法と確かめ方、PyInstaller でのまとめ方、GitHub Actions でリリースを作る流れ |
| [完全解析から学ぶAI（AlphaGo型）](docs/alphago.md) | 完全解析の表から400万局面の学習データを作り、最善手をまねさせる教師あり学習、自己対戦で鍛えると正解から離れることと、お手本を混ぜて防ぐ方法、AlphaZero型・AlphaBeta との比較 |
| [強化学習AI（AlphaZero型）](docs/alphazero.md) | 自己対戦だけで強くなる AI。ネットワーク・MCTS（PUCT）・自己対戦・学習の仕組み、C++ 版の MCTS、正解との一致率、京都将棋での学習と対局、ブラウザで動かすための C++ の推論 |

**技術の解説**

| ページ | 内容 |
|---|---|
| [工夫と開発の記録](docs/highlights.md) | 完全解析・探索・圧縮・ブラウザ版・画面・京都将棋・強化学習・評価で工夫したことの一覧、開発の流れ、試したがやめた方法 |
| [使っている技術とサービス](docs/tech_stack.md) | C++ / CMake / pybind11 / uv / PyTorch / CUDA / React / WebAssembly / GitHub Actions・Pages などが、それぞれ何で、中でどう動き、ここでどう使っているか |
| [ビルドの仕組み](docs/build.md) | `uv sync` から `import dobutsu` までに起きること、pybind11 の中身、編集可能インストール、PyTorch の GPU 版、MinGW でのビルド |
| [GPU と高速化](docs/performance.md) | GPU の中で何が起きているか、自己対戦を数十倍速くした記録（C++ 化・非同期化・CUDA Graphs）と測り方 |

<sub>全体の方針と今後の計画：[設計メモ](docs/DESIGN.md)</sub>

---

## ✨ ハイライト

- **[全局面の完全解析](docs/solver.md)**：到達できる全246,803,167局面を後退解析（決着した局面から逆向きに勝ち負けを決めていく方法）で解き、
  初期局面は「後手必勝・78手」と、先行研究 [1] の結果を再現
- **[正解を物差しにしたAIの比較](docs/ai.md#比較どれだけ正解の手を選べるか)**：2,000局面で、各AIが完全解析の最善手を選んだ割合を計測
- **[探索の工夫の効果を計測](docs/ai.md#探索の工夫で読む局面はどれだけ減るか)**：αβ法（結論が変わらない手を読まずに省く方法）・手の並べ替え・置換表（一度読んだ局面を覚えておく表）で、7手先まで読むときの局面数が約1/1,400に
- **[解析表を何も失わずに1/17へ圧縮](docs/compression.md)**：2.35GBの表に最善手まで入れて137MBに。GitHub Pages に置き、サーバーなしで完全解析AIと対局・解析できる
- **[1つのC++コアを Python とブラウザで共用](docs/architecture.md)**：pybind11 と WebAssembly で同じコードを使い、画面も1つを2通りに使う
- **[対局後の振り返り](docs/gui.md#形勢の推移)**：完全解析で、対局のどこで勝ち負けが入れ替わったかをグラフと棋譜の印で示す

---

## 📊 主な結果

### 完全解析

| 項目 | 値 |
|---|---|
| 局面数（左右反転・先後入れ替えを同一視） | 246,803,167 |
| 手番側の勝ち／負け／どちらも勝ちに持ち込めない | 196,773,087 ／ 47,347,380 ／ 2,682,700 |
| 初期局面 | **後手必勝・78手** |
| 決着までの最長手数 | 173手 |
| 計算時間（1スレッド） | 列挙 363.6秒 ＋ 後退解析 992.8秒 |

### 各AIは、どれだけ正解の手を選べるか

初期局面からランダムに進めた局面のうち、重複を除いた991局面（1手で勝てる局面は除く）で、各AIが選んだ手を完全解析と照らし合わせました。

| AI | 設定 | 最善手一致率 | 勝敗を保つ率 |
|---|---|---:|---:|
| ランダム | — | 20.7% | 32.0% |
| 1手読み | — | 58.9% | 75.8% |
| Minimax | 深さ3 | 72.6% | 86.5% |
| AlphaBeta | 深さ8 | **88.2%** | 93.0% |
| 手加減AI | 完全解析どおりに指す割合70%・外したときは深さ3 | 91.8% | 96.6% |
| AlphaZero型（強化学習） | 1手に128回読む | 80.2% | 96.6% |
| AlphaGo型（完全解析＋強化学習） | 1手に128回読む | 88.8% ※ | **97.3%** ※ |
| Perfect（完全解析） | — | 100% | 100% |

最善手一致率は「完全解析の最善手を選んだ割合」、勝敗を保つ率は「勝ち（または決着しない）局面で、その結果を失わない手を選んだ割合」です。
探索AIは深く読むほど一致率が上がり、自己対戦（自分自身との対局）だけで学んだ AlphaZero型は、勝ちの局面で勝ちを逃さない率が最も高くなりました
（深さ4・6・8の比較や重複を含めた2,000局面での結果は [各AIの仕組みと比較](docs/ai.md#比較どれだけ正解の手を選べるか)）。
完全解析の手をまねてから鍛えた AlphaGo型は、最短の勝ち方を選ぶ力でも深さ8の AlphaBeta を上回りました
（※ 左右反転した局面も同じとみなして重複を除いた988局面での値。同じ988局面で AlphaBeta 深さ8 は 87.5%・93.5%、AlphaZero型は 79.3%・96.3%。[AlphaGo型：結果](docs/alphago.md#結果alphazero型との比較)）。

### 解析表の圧縮

| | 大きさ |
|---|---:|
| 元の解析表（局面を表す数＋勝ち負けと手数） | 2.35GB |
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

強化学習（AlphaZero型）は、GPU 版の PyTorch を入れてから学習を始めます（詳しくは [強化学習AI（AlphaZero型）](docs/alphazero.md)）。

```powershell
uv sync --group rl                                          # CUDA 版の PyTorch を入れる
uv run python -m dobutsu.rl.alphazero --name dobutsu_v1     # runs/alphazero/dobutsu_v1/ に結果を保存
```

ブラウザ版を手元で試すには、圧縮版の表を作ってから、画面を Pages 用にビルドします。

```powershell
uv run dobutsu-online-table    # data/pages/ に圧縮版の表を作る（約4分）
node tools/static_range_server.mjs data/pages 8788
cd web/frontend; $env:VITE_PERFECT_DATA_URL = "http://localhost:8788/"; npm run dev:pages
```

---

## 📁 ディレクトリ構成

```
core/            C++ コア（局面・合法手・評価関数・探索・後退解析。京都将棋は kyoto/）
  include/rl/    AlphaZero型の MCTS（動物将棋・京都将棋で共通）と、学習したネットの推論
  bindings/      Python 用（pybind11）
  wasm/          ブラウザ用（Emscripten）
  tests/         C++ のテスト
python/dobutsu/  AI（agents/）、AI同士の対局（arena）、表の変換、ローカル版のサーバー（web/）
  kyoto/         京都将棋の AI
  rl/            強化学習（局面の入力・ネットワーク・MCTS・自己対戦と学習・評価）
web/frontend/    画面（React + TypeScript + Vite）
models/          学習した強化学習AIの重み（ブラウザ版・ローカル版で使う）
tests/           Python のテスト
tools/           計測用スクリプト、手元確認用のサーバー
results/         計測結果・解析ログ
docs/            ドキュメント
runs/            強化学習の結果（ネット・学習曲線。Git には入れない）

```

---

## 📝 ルール

3×4マスの盤で、ライオン・きりん・ぞう・ひよこの4種類の駒を使う小さな将棋です [7]。

- ライオンは全方向、きりんは縦横、ぞうは斜めに1マス、ひよこは前に1マス動ける
- 相手のライオンを取るか、自分のライオンが相手陣の最奥に入って次の相手の手で取られなければ勝ち（トライ）
- 取った駒は持ち駒になり、空いたマスに打てる。ひよこは相手陣の最奥でにわとりに成る（にわとりは前・横・後ろ・斜め前に動ける）
- 千日手：同じ局面が3回目に現れたら、その局面を作った側の負け（このプロジェクトでの設定。手数の上限はなし）

---

## 🔭 今後

- **強化学習AI**：[AlphaZero型](docs/alphazero.md) と [AlphaGo型](docs/alphago.md) は作成済み。ほかの強化学習の方法（局面ごとの価値を表に覚える表形式Q学習、その表をニューラルネットワークで置き換えた DQN など）も同じ物差しで比べる
- **[京都将棋](docs/kyoto.md)**：5×5マスで、指すたびに駒が裏返る将棋。ルールエンジン・探索AI・AlphaZero型の AI が完成し、ローカル版・ブラウザ版で対局できる。
  AlphaZero型は600反復（自己対戦と学習のくり返し600回）の学習で AlphaBeta（深さ6）に 62勝38敗、1手1秒どうしでも AlphaBeta に 60勝40敗。1手400回読むと深さ8にも 54勝46敗（[強さの測り方](docs/strength.md)）。学習は600反復目で頭打ちになり、次は同じ時間でより正しく読む工夫を試す。局面がはるかに多く、全局面の解析は難しい見込み。もっと強い AI を目ざす目標と案は [京都将棋：この先](docs/kyoto.md#この先もっと強い-ai-を目ざす) にまとめた

---

## 📚 参考文献

1. 田中哲朗「『どうぶつしょうぎ』の完全解析」情報処理学会研究報告, Vol.2009-GI-22, No.3, 2009.
2. K. Thompson. "Retrograde Analysis of Certain Endgames." *ICCA Journal*, 9(3):131–139, 1986.
3. D. E. Knuth, R. W. Moore. "An Analysis of Alpha-Beta Pruning." *Artificial Intelligence*, 6(4):293–326, 1975.
4. S. Russell, P. Norvig. *Artificial Intelligence: A Modern Approach*, 4th ed., Pearson, 2020.（第5章 敵対的探索）
5. Chess Programming Wiki（置換表・キラー手・ヒストリー・MVV-LVA・静止探索の各項目）. https://www.chessprogramming.org/
6. J. Schaeffer et al. "Checkers Is Solved." *Science*, 317(5844):1518–1522, 2007.
7. どうぶつしょうぎ（考案: 北尾まどか、デザイン: 藤田麻衣子、日本女子プロ将棋協会, 2008）.

強化学習AIの参考：R. Coulom, "Efficient Selectivity and Backup Operators in Monte-Carlo Tree Search," *CG 2006*, 2007 ／
V. Mnih et al., "Human-level control through deep reinforcement learning," *Nature*, 518:529–533, 2015 ／
D. Silver et al., "A general reinforcement learning algorithm that masters chess, shogi, and Go through self-play," *Science*, 362(6419):1140–1144, 2018.

### 使用したソフトウェア

C++20 / CMake / [pybind11](https://github.com/pybind/pybind11) / [scikit-build-core](https://github.com/scikit-build/scikit-build-core) /
[Emscripten](https://emscripten.org/) / [FastAPI](https://fastapi.tiangolo.com/) / [React](https://react.dev/) / [Vite](https://vite.dev/) /
[NumPy](https://numpy.org/) / [PyTorch](https://pytorch.org/) / [pytest](https://pytest.org/) / [uv](https://docs.astral.sh/uv/) / GitHub Pages / GitHub Actions

開発には [Claude Code](https://www.anthropic.com/claude-code)（Anthropic の AI によるプログラミングの道具）を使いました（[使っている技術とサービス](docs/tech_stack.md#claude-code)）。

---

## 📄 ライセンス

- プログラム：[MIT ライセンス](LICENSE)
- データ（完全解析の表・学習した AI の重み・実験の記録・ドキュメント）：[CC BY 4.0](LICENSE-DATA.md)（作者を表示すれば、商用を含めて自由に使えます）

「どうぶつしょうぎ」の名前と駒のデザインは考案者のもので、このライセンスの対象ではありません（[データのライセンス](LICENSE-DATA.md#対象にならないもの)）。
