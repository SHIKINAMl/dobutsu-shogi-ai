#include "kyoto/eval.hpp"

#include <bit>

namespace kyoto {

namespace {

// 京都将棋の駒は1手ごとに裏返るので、今の面の価値だけでなく、次に裏返る面の価値も効いてくる。
// そこで「今の面」と「裏の面」の平均に近い値にしてある
constexpr int kFaceValue[kFaces] = {
    300,  // 歩（次は飛になる）
    500,  // 飛
    420,  // と
    360,  // 香
    450,  // 銀
    480,  // 角
    450,  // 金
    380,  // 桂
    0,    // 玉
};
constexpr int kHandValue[kHandKinds] = {540, 450, 520, 480};  // 歩飛・と香・銀角・金桂

constexpr int kControl = 6;        // 利いているマス1つごと
constexpr int kKingZoneAttack = 18; // 相手の玉の周りのマスに利いているごと
constexpr int kKingZoneDefend = 6;  // 自分の玉の周りのマスに利いているごと

int side_score(const Position& pos, Color c, uint32_t my_att, uint32_t their_att) {
  int s = 0;
  for (uint32_t b = pos.occupancy(c); b; b &= b - 1) s += kFaceValue[cell_face(pos.cell(std::countr_zero(b)))];
  for (int k = 0; k < kHandKinds; ++k) s += pos.hand(c, k) * kHandValue[k];
  s += kControl * std::popcount(my_att);
  const int their_king = pos.king_square(opposite(c));
  const int my_king = pos.king_square(c);
  if (their_king >= 0) {
    const uint32_t zone = attacks(opposite(c), KING, their_king, 0) | square_bit(their_king);
    s += kKingZoneAttack * std::popcount(my_att & zone);
  }
  if (my_king >= 0) {
    const uint32_t zone = attacks(c, KING, my_king, 0);
    s += kKingZoneDefend * std::popcount(my_att & zone & ~their_att);
  }
  return s;
}

}  // namespace

int face_value(Face f) { return kFaceValue[f]; }
int hand_value(int kind) { return kHandValue[kind]; }

int evaluate(const Position& pos) {
  const Color us = pos.side_to_move(), them = opposite(us);
  const uint32_t a_us = pos.attacked_by(us), a_them = pos.attacked_by(them);
  return side_score(pos, us, a_us, a_them) - side_score(pos, them, a_them, a_us);
}

}  // namespace kyoto
