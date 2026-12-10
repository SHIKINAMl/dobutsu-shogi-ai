// 京都将棋の評価関数（探索の末端で局面の良し悪しを点数にする）
#pragma once

#include "kyoto/position.hpp"

namespace kyoto {

// 点数はすべて「手番側から見て」。歩1枚 = 100点が目安。勝ち負けの点数は動物将棋と同じ
inline constexpr int kMate = 100000;             // 勝ち（kMate - 手数 で、早い勝ちほど高い）
inline constexpr int kMateBound = kMate - 1000;  // これ以上なら勝ち負けを読み切っている
inline constexpr int kInfinity = kMate + 1;

int face_value(Face f);   // 盤上の駒の価値（玉は 0）
int hand_value(int kind); // 持ち駒の価値（打つ面を選べるぶん高い）

// 決着していない局面の評価値（手番側から見て）。
// 駒の価値 ＋ 利いているマスの数 ＋ 玉の周りの安全さ
int evaluate(const Position& pos);

}  // namespace kyoto
