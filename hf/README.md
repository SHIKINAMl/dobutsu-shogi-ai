---
pretty_name: Dobutsu Shogi Perfect Play Table
tags:
  - game
  - shogi
  - dobutsu-shogi
  - retrograde-analysis
size_categories:
  - 100M<n<1B
---

# 動物将棋 完全解析データ（Dobutsu Shogi Perfect Play Table）

動物将棋の初期局面から到達できる全 **246,803,167 局面**（左右反転・先後入れ替えを同一視）について、
後退解析で求めた「手番側の勝ち／負け／決着しない」と「決着までの手数」、および最善手を収めたデータです。

- 初期局面は **後手必勝・78手**
- 最も長い決着は173手
- どちらも勝ちに持ち込めない局面は 2,682,700

作成プログラムと詳しい説明: https://github.com/SHIKINAMl/dobutsu-shogi-ai
同じ解析結果（圧縮版）を使って、ブラウザで Perfect AI と対局できます: https://shikinaml.github.io/dobutsu-shogi-ai/

## ルール

- ライオンを取るか、ライオンが相手の陣地に入って次の手番まで取られなければ勝ち（トライ）
- 取った駒は持ち駒になる。ひよこは相手の陣地でにわとりに成る（打ったひよこは成らない）
- 千日手: 同じ局面を3回目に作った側の負け（このデータは手順によらない値なので、千日手は含まない）

## ファイル

| ファイル | 大きさ | 内容 |
|---|---|---|
| `perfect_direct.bin` | 2.71GB | 区画（4096局面ずつ）を並べたもの |
| `perfect_index.bin` | 482KB | 各区画の先頭のキー（uint64, little endian） |
| `perfect_meta.json` | - | 局面数・区画の大きさなど |

区画 `i` はファイルの先頭から `i × 4096 × 11` バイト目にあり、区画の局面数を `n`（最後の区画以外は4096）として、

1. キー: uint64 × n（昇順）
2. 結果: uint16 × n … 0 = どちらも勝ちに持ち込めない、それ以外は `(勝ちなら 0x8000) | 決着までの手数`（手番側から見て）
3. 最善手: uint8 × n … 正規化した向きの局面での手の番号（255 = 合法手なし）

が続きます。キーは局面を手番側から見た向きにそろえ、左右反転のうち小さいほうを取った58ビットの値（`canonical_key`）です。
キーと手の番号の詳しい定義は、GitHub の `core/include/dobutsu/position.hpp` を参照してください。

1局面を引くには、索引を二分探索して区画を決め、その区画（約45KB）だけを HTTP の Range で読みます。
