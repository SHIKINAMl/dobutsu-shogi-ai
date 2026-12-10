// 評価関数（探索の末端で局面の良し悪しを点数にする）
#pragma once

#include "dobutsu/position.hpp"

namespace dobutsu {

// 点数はすべて「手番側から見て」。ヒヨコ1枚 = 100点が目安
inline constexpr int kMate = 100000;              // 勝ち（kMate - 手数 で、早い勝ちほど高い）
inline constexpr int kMateBound = kMate - 1000;   // これ以上なら勝ち負けを読み切っている
inline constexpr int kKnownWin = 20000;           // 評価関数が静的に見つけた「2手以内の勝ち」
inline constexpr int kInfinity = kMate + 1;

int piece_value(PieceType t);  // 盤上の駒の価値（ライオンは 0）
int hand_value(PieceType t);   // 持ち駒の価値（どこにでも打てるぶん少し高い）

struct EvalWeights {
  int lion_advance = 8;  // ライオンが1段前に出るごと
  int control = 4;       // 利いているマス1つごと
  int hanging_ratio = 2; // 守られていない相手の駒を取れるとき、その価値の 1/ratio を加える
};

// 決着していない局面の評価値（手番側から見て）。
// 次の3つは探索しなくても分かるので kKnownWin を返す:
//   1. 相手のライオンを取れる                       → 勝ち
//   2. 相手がトライしていて、そのライオンを取れない   → 負け
//   3. 自分のライオンが、相手に取られない最奥のマスへ動ける → 勝ち
int evaluate(const Position& pos, const EvalWeights& w = {});

}  // namespace dobutsu
