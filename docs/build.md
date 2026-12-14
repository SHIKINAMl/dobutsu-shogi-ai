# ビルドの仕組み（C++ と Python をつなぐ）

[← README に戻る](../README.md#-ドキュメント読む順番) ／ 前：[使っている技術とサービス](tech_stack.md) ／ 次：[GPU と高速化](performance.md)

このプロジェクトでは、速さが要る部分を C++ で書き、それを Python から `import dobutsu` で使います。
このページでは、`uv sync` と打ってから `import dobutsu` できるようになるまでに何が起きているかと、
開発用 PC（Visual Studio の C++ ツールがない Windows）でビルドを通したときに起きた問題と解決を説明します。

- [全体の流れ](#全体の流れ)
- [uv sync で起きること](#uv-sync-で起きること)
- [CMakeLists.txt の中身](#cmakeliststxt-の中身)
- [pybind11 の中身](#pybind11-の中身)
- [編集可能インストールの仕組みと、その落とし穴](#編集可能インストールの仕組みとその落とし穴)
- [uv と PyTorch の GPU 版](#uv-と-pytorch-の-gpu-版)
- [MinGW でのビルド](#mingw-でのビルド)：MSVC がないとき / [日本語のパスと Ninja](#日本語のパスと-ninja) / [DLL が見つからない問題と静的リンク](#dll-が見つからない問題と静的リンク)

---

## 全体の流れ

```mermaid
flowchart TB
  A["uv sync"] --> B["uv：pyproject.toml と uv.lock を読む<br/>依存パッケージを .venv に入れる"]
  B --> C["このプロジェクト自身をビルド<br/>（ビルドバックエンド = scikit-build-core）"]
  C --> D["CMake：CMakeLists.txt を読み、<br/>Ninja 用の手順書を作る"]
  D --> E["Ninja：コンパイラを並列に呼ぶ"]
  E --> F["GCC / MSVC：C++ → 機械語<br/>pybind11 が橋渡しのコードを作る"]
  F --> G["_core.cp312-win_amd64.pyd<br/>（Python から読める DLL）"]
  G --> H["編集可能インストール<br/>.venv に .pyd と「案内役」を置く"]
  H --> I["import dobutsu<br/>python/dobutsu/ の .py ＋ .venv の .pyd"]
```

| 段階 | 道具 | 入力 | 出力 |
|---|---|---|---|
| 依存関係を解く | uv | `pyproject.toml` | `uv.lock`（全パッケージの版を固定） |
| パッケージを入れる | uv | `uv.lock` | `.venv/`（プロジェクト専用の Python 環境） |
| C++ のビルドを頼む | scikit-build-core | `[tool.scikit-build]` の設定 | CMake の呼び出し |
| 手順書を作る | CMake | `CMakeLists.txt` | `build.ninja` |
| コンパイル | Ninja ＋ GCC/MSVC | `core/**/*.cpp`、`core/bindings/*` | `_core.*.pyd` |

---

## uv sync で起きること

[pyproject.toml](../pyproject.toml) の要点です。

```toml
[build-system]
requires = ["scikit-build-core>=0.10", "pybind11>=2.13"]   # ビルドに必要な道具
build-backend = "scikit_build_core.build"                 # ビルドを担当するもの

[project]
dependencies = ["fastapi>=0.115", "uvicorn[standard]>=0.30"]  # 動かすのに必要なもの

[dependency-groups]
dev = ["httpx>=0.27", "numpy>=2", "pytest>=8"]   # 開発用（uv sync で入る）
rl  = ["numpy>=2", "torch>=2.9"]                 # 強化学習用（uv sync --group rl で入る）

[tool.scikit-build]
wheel.packages = ["python/dobutsu"]   # Python のファイルの場所
cmake.build-type = "Release"          # 最適化してビルド
```

1. **依存関係を解く**：uv は、書かれた条件（「numpy 2 以上」など）をすべて満たす版の組み合わせを探し、
   `uv.lock` に書きます。すでに `uv.lock` があれば、それに従います。
2. **パッケージを入れる**：`.venv/` に、ロックファイルどおりの版を入れます。uv はダウンロードしたものを
   PC 全体のキャッシュに置き、`.venv` へはリンクやコピーで入れるので、2回目以降はとても速いです。
3. **このプロジェクト自身をビルドする**：`[build-system]` の道具（scikit-build-core と pybind11）を
   一時的な環境に入れ、scikit-build-core に「編集可能な形でビルドして」と頼みます（PEP 517・PEP 660 という決まり）。
4. scikit-build-core は CMake を呼び、`SKBUILD=ON` を渡します。`CMakeLists.txt` はこれを見て Python モジュールを作ります。

C++ のファイルを書き換えたら、もう一度 `uv sync` すると作り直されます
（変わっていないと判断されたときは `uv sync --reinstall-package dobutsu-ai` で強制できます）。

---

## CMakeLists.txt の中身

[CMakeLists.txt](../CMakeLists.txt) は、同じソースから4種類のものを作り分けます。

```mermaid
flowchart LR
  SRC["core/src/*.cpp<br/>core/include/**"] --> LIB["dobutsu_core<br/>（静的ライブラリ）"]
  LIB --> T["core_tests / kyoto_tests<br/>（C++ のテスト）"]
  LIB --> PY["_core<br/>（Python モジュール）"]
  BIND["core/bindings/*"] --> PY
  LIB --> W["dobutsu.mjs<br/>（WebAssembly）"]
  WASM["core/wasm/wasm_api.cpp"] --> W
```

| 作るもの | 条件 | 中身 |
|---|---|---|
| `dobutsu_core` | いつも | ルール・探索・完全解析の本体。静的ライブラリ（`.a`/`.lib`）にして、ほかの3つに組み込む |
| C++ のテスト | `DOBUTSU_BUILD_TESTS=ON`（Python のビルドでは OFF） | `core/tests/` |
| `_core`（Python） | `SKBUILD`（scikit-build-core から呼ばれたとき） | `pybind11_add_module(_core core/bindings/module.cpp)` |
| WebAssembly | `EMSCRIPTEN`（`emcmake cmake` で呼んだとき） | `core/wasm/wasm_api.cpp` |

MCTS（[core/include/rl/mcts.hpp](../core/include/rl/mcts.hpp)）は **ヘッダーだけ** で書いたテンプレートなので、
`dobutsu_core` には入らず、Python モジュールの中で動物将棋用・京都将棋用の2つが作られます（テンプレートの実体化）。

`POSITION_INDEPENDENT_CODE ON` は、静的ライブラリを DLL（`.pyd`）の中に入れられるようにするための指定です
（Linux では、DLL に入れるコードはどのアドレスに読み込まれても動く形にする必要がある）。

---

## pybind11 の中身

### Python のモジュールは C の関数で作れる

Python（CPython）は C 言語で書かれていて、「C で書いた関数を Python のモジュールとして見せる」ための決まった手順（**C API**）があります。
Python が `import dobutsu._core` を実行すると、`_core.cp312-win_amd64.pyd` という DLL を読み込み、
その中の `PyInit__core` という名前の C の関数を呼びます。この関数がモジュールのオブジェクトを作って返します。

ファイル名の `cp312` は CPython 3.12 用、`win_amd64` は 64ビット Windows 用という意味です。
C API は Python の版によって少しずつ違うので、版ごとにビルドが必要です。

### pybind11 がしてくれること

C API を直接使うと、引数の取り出し・型の確認・参照カウント（いつオブジェクトを捨てるか）などを、関数ごとに手で書く必要があります。
pybind11 は C++ の **テンプレート**（型を引数にとるコードの雛形）を使って、それを自動で作ります。

```cpp
PYBIND11_MODULE(_core, m) {           // ← PyInit__core を作るマクロ
  py::class_<Position>(m, "Position")  // ← Python のクラス Position を作る
      .def_static("initial", &Position::initial)
      .def("legal_moves", [](const Position& p) { return to_vector(p.legal_moves()); })
      .def("after", &Position::after, py::arg("move"));
}
```

`.def("after", &Position::after)` と書くと、pybind11 は `Position::after` の型（`Position (Position::*)(Move) const`）を
コンパイル時に調べて、次のような橋渡しの関数を作ります。

1. Python から渡された引数（`self` と `move`）が、それぞれ `Position` と `Move` かを確かめる（違えば `TypeError`）
2. Python のオブジェクトの中に入っている C++ のオブジェクトを取り出す
3. C++ の `after` を呼ぶ
4. 戻り値の `Position` を新しい Python のオブジェクトに包んで返す

型の変換は「型キャスター」が受け持ちます。`int`・`float`・`bool`・`str` のほか、`<pybind11/stl.h>` を入れると
`std::vector` ↔ `list`、`std::pair` ↔ `tuple` も自動で変換されます。C++ の例外も Python の例外に変わります
（`std::invalid_argument` → `ValueError`、`std::out_of_range` → `IndexError`、`std::logic_error` → `RuntimeError`）。

### numpy の配列を、コピーせずに受け渡す

強化学習の MCTS（[core/bindings/rl_bindings.hpp](../core/bindings/rl_bindings.hpp)）では、ニューラルネットワーク（ネット）の入力・出力を numpy の配列でやりとりします。

```cpp
.def("scatter", [](M& self, py::array_t<float, py::array::c_style | py::array::forcecast> logits,
                   py::array_t<float, py::array::c_style | py::array::forcecast> values) {
  const float* lp = logits.data();   // numpy の配列のメモリを、そのまま C++ から読む
  py::gil_scoped_release release;    // ここから先は Python のオブジェクトに触らないので、GIL を外す
  self.scatter(lp, values.data());
})
```

- `py::array_t<float, c_style | forcecast>`：「float32 の、行の順にすき間なく並んだ配列」を受け取る。
  型や並びが違えば、そのときだけ変換したコピーを作る
- `data()` は numpy の配列のメモリを指すポインタで、コピーは起きない

### GIL を外す

Python には **GIL**（Global Interpreter Lock）という、「Python のオブジェクトを触れるのは同時に1つのスレッドだけ」というロックがあります。
C++ の重い処理の間は Python のオブジェクトに触らないので、`py::gil_scoped_release` で GIL を手放します。
こうすると、その間に別の Python スレッドが動けますし、C++ の中で自分でスレッドを立てて並列に計算することもできます
（MCTS の `threads` 引数）。

---

## 編集可能インストールの仕組みと、その落とし穴

`uv sync` は、このプロジェクトを **編集可能インストール**（editable install）で入れます。
Python のファイルを書き換えたら、インストールし直さなくてもすぐ反映される入れ方です。

scikit-build-core の編集可能インストールでは、`.venv/Lib/site-packages/` に次のものが置かれます。

| ファイル | 役割 |
|---|---|
| `dobutsu/_core.cp312-win_amd64.pyd` | ビルドした C++ のモジュール（本物はここだけ） |
| `_editable_skbc_dobutsu_ai.pth` | Python の起動時に読まれ、次のファイルを import させる |
| `_editable_skbc_dobutsu_ai.py` | 「案内役」の finder を、import の仕組み（`sys.meta_path`）の **先頭** に差し込む |

Python が `import dobutsu` を実行すると、`sys.meta_path` に並んだ finder に順に「このモジュールを知っているか」を聞きます。
差し込まれた案内役は「`dobutsu` の `.py` はリポジトリの `python/dobutsu/`、`dobutsu._core` は site-packages の `.pyd`」と答えます。
こうして、リポジトリの Python ファイルとビルドした C++ が、1つのパッケージのように見えます。

### 落とし穴1：PYTHONPATH で別の版を読ませられない

案内役は、普通のファイル探し（`sys.path` を順に見る仕組み、`PYTHONPATH` もここに入る）より **先に** 聞かれます。
そのため、「試しに作った別の `.pyd` を `PYTHONPATH` で先に読ませる」ことができません。
今回、学習を走らせたまま新しい C++ を試したときは、テスト用のスクリプトの最初で案内役を外してから import しました。

```python
import sys
sys.meta_path = [f for f in sys.meta_path if "editable" not in type(f).__module__.lower()]
sys.path.insert(0, r"...\試し用のフォルダ")   # ここに python/dobutsu の複製と新しい .pyd を置いた
import dobutsu
```

### 落とし穴2：使っている途中の .pyd は置き換えられない（Windows）

Windows では、プログラムが読み込んでいる DLL のファイルは、ほかのプログラムから上書きも削除もできません。
学習のプロセスが `_core.pyd` を読み込んでいる間は、`uv sync` で C++ を作り直せません。
長い学習を走らせているときは、上のように別のフォルダでビルドして試し、学習が終わってから入れ替えます。

---

## uv と PyTorch の GPU 版

PyTorch は、同じ版でも「CPU だけ版」と「CUDA の版ごとの GPU 版」が別々に配られています。
PyPI（Python の標準の配布サーバー）の Windows 版は CPU だけ版なので、GPU 版は PyTorch の配布サーバーから取る必要があります。

```toml
[tool.uv.sources]
torch = { index = "pytorch-cuda" }      # torch だけは、この配布元から取る

[[tool.uv.index]]
name = "pytorch-cuda"
url = "https://download.pytorch.org/whl/cu130"   # CUDA 13.0 向けのビルド
explicit = true                          # 名前を指定したパッケージ以外は、ここを見ない
```

- 入る版は `torch==2.14.1+cu130` のように、`+` の後ろに CUDA の版が付きます（「ローカル版」という版の書き方）
- GPU 版の wheel には、CUDA の実行時ライブラリと cuDNN が入っています。**CUDA Toolkit を別に入れる必要はなく**、
  必要なのは NVIDIA のドライバだけです
- ドライバは、自分が対応する CUDA の版以下で作られたプログラムを動かせます。開発用 PC のドライバ（610.88）は CUDA 13.3 まで対応しているので、
  CUDA 13.0 向けの PyTorch が動きます（`nvidia-smi` の表示の上の行に `CUDA UMD Version` として出る）
- `explicit = true` にしないと、uv が numpy なども PyTorch の配布サーバーから探してしまい、思わぬ版が入ることがあります

GPU が使えるかは次で確かめられます。

```powershell
uv run python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

---

## MinGW でのビルド

開発用 PC には Visual Studio 2019・2022 が入っていましたが、**C++ のツール（MSVC）は入っていません** でした
（Visual Studio は、使う言語ごとに「ワークロード」を選んで入れる）。代わりに MinGW-w64 の GCC 14 があったので、それでビルドしました。
ここでは、そのときに起きた3つの問題を順に説明します。

```powershell
# 最終的に使っている設定
$env:CMAKE_GENERATOR = "Ninja"
$env:CC = "gcc"; $env:CXX = "g++"
$env:CMAKE_ARGS = "-DCMAKE_SHARED_LINKER_FLAGS=-static -DCMAKE_MODULE_LINKER_FLAGS=-static"
uv sync --group rl
```

### 問題1：CMake が NMake を選んで失敗する

CMake は、何も指定しないと Windows では Visual Studio か NMake（MSVC 付属の make）を使おうとします。
MSVC がないので、`'nmake' '-?' failed` と出て止まりました。
環境変数 `CMAKE_GENERATOR` で手順書の形式（ジェネレーター）を、`CC`・`CXX` でコンパイラを指定して解決します
（scikit-build-core は、これらの環境変数を CMake に渡す）。

### 日本語のパスと Ninja

ジェネレーターを `MinGW Makefiles` にすると、今度は次のエラーになりました。

```
mingw32-make: *** No rule to make target 'C:/Users/.../ドキュメント/my-projects/dobutsu-shogi-ai/core/src/position.cpp'
```

ファイルは確かにあるのに「ない」と言われます。原因は、リポジトリが **日本語を含むフォルダ**（OneDrive の `ドキュメント`）にあることです。
CMake は手順書を UTF-8 で書きますが、Windows 版の `mingw32-make` はファイル名を Windows の古い文字コード（日本語版では Shift_JIS 系の CP932）として扱うため、
`ドキュメント` が別の文字列になってしまい、ファイルが見つかりません。

**Ninja** は Windows でもファイル名を UTF-8 として扱えるので、ジェネレーターを `Ninja` にすると通りました
（Ninja は scikit-build-core が自動で用意する）。

> 補足：プロジェクトの `pyproject.toml` には「build-dir は指定しない（一時フォルダでビルドする）」とあります。
> これは MSVC がパスの長さの上限（260文字）で失敗するのを避けるための設定で、ビルドの中間ファイルは `C:\Users\...\Temp\` の下にできます。

### DLL が見つからない問題と静的リンク

ビルドは通りましたが、`import dobutsu` で次のエラーになりました。

```
ImportError: DLL load failed while importing _core: 指定されたモジュールが見つかりません。
```

`.pyd` 自体はあるのに「見つからない」と言われるのは、**`.pyd` が必要とする別の DLL** が見つからないためです。
GCC で作ったプログラムは、実行時に GCC の部品を DLL として読み込みます。

| DLL | 中身 |
|---|---|
| `libstdc++-6.dll` | C++ の標準ライブラリ（`std::vector` など） |
| `libgcc_s_seh-1.dll` | 例外処理などの低レベルの部品 |
| `libwinpthread-1.dll` | スレッド（`std::thread`） |

これらは `C:\mingw64\bin` にありますが、Python 3.8 以降は、DLL の依存先を探すときに `PATH` を見なくなりました（セキュリティのため）。
そのため、ターミナルからは `g++` が使えても、Python からは見つかりません。

解決には、これらの部品を `.pyd` の中に取り込む **静的リンク**（リンカに `-static` を渡す）を使いました。
`.pyd` が少し大きくなる代わりに、ほかの DLL なしで単体で動きます。Python モジュールは CMake では「モジュール」として作られるので、
`CMAKE_MODULE_LINKER_FLAGS` にも同じ指定が必要です。

### MSVC があれば

Visual Studio Installer で「C++ によるデスクトップ開発」を入れれば、何も設定せずに `uv sync` だけでビルドできます
（README の「動かし方」はこちらを想定）。MinGW の設定は、MSVC がない PC のための回避策です。
