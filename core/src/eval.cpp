#include "dobutsu/eval.hpp"

#include <algorithm>
#include <bit>

namespace dobutsu {

namespace {

constexpr int kPieceValue[kPieceTypes] = {100, 320, 280, 0, 360};  // C G E L H
constexpr int kHandValue[kHandTypes] = {120, 380, 330};             // C G E

constexpr uint16_t goal_mask(Color c) {
  return c == SENTE ? uint16_t(0b000000000111) : uint16_t(0b111000000000);
}

// ライオンが初期位置から何段前に出たか
constexpr int lion_progress(Color c, int sq) { return c == SENTE ? (kRows - 1 - row_of(sq)) : row_of(sq); }

}  // namespace

int piece_value(PieceType t) { return kPieceValue[t]; }
int hand_value(PieceType t) { return t < kHandTypes ? kHandValue[t] : 0; }

int evaluate(const Position& pos, const EvalWeights& w) {
  const Color us = pos.side_to_move(), them = opposite(us);
  const uint16_t att_us = pos.attacked_by(us);
  const uint16_t att_them = pos.attacked_by(them);
  const int our_lion = pos.lion_square(us);
  const int their_lion = pos.lion_square(them);

  // 1. 相手のライオンを取れる
  if (att_us & square_bit(their_lion)) return kKnownWin;
  // 2. 相手のライオンが最奥にいて、取れない（1 で取れないことは分かっている）
  if (row_of(their_lion) == goal_row(them)) return -kKnownWin;
  // 3. 自分のライオンが、相手に取られない最奥のマスへ動ける
  if (attacks(us, LION, our_lion) & goal_mask(us) & ~pos.occupancy(us) & ~att_them) return kKnownWin - 1;

  int score = 0;

  // 駒の価値
  int best_hanging = 0;
  for (int sq = 0; sq < kSquares; ++sq) {
    const Cell x = pos.cell(sq);
    if (x == kEmpty) continue;
    const int v = kPieceValue[cell_type(x)];
    if (cell_color(x) == us) {
      score += v;
    } else {
      score -= v;
      // 守られていない相手の駒を取れる（手番はこちらなので、次に取れる）
      if ((att_us & square_bit(sq)) && !(att_them & square_bit(sq))) best_hanging = std::max(best_hanging, v);
    }
  }
  for (int t = 0; t < kHandTypes; ++t)
    score += (pos.hand(us, PieceType(t)) - pos.hand(them, PieceType(t))) * kHandValue[t];
  if (w.hanging_ratio > 0) score += best_hanging / w.hanging_ratio;

  // ライオンの前進（トライの脅威）
  score += w.lion_advance * (lion_progress(us, our_lion) - lion_progress(them, their_lion));

  // 盤の支配（利いているマスの数）
  score += w.control * (std::popcount(att_us) - std::popcount(att_them));

  return score;
}

std::vector<Move> table_move_order(const Position& pos) {
  MoveList ml;
  pos.generate_moves(ml);
  std::vector<std::pair<int, Move>> scored;
  for (Move m : ml) {
    const Position c = pos.after(m);
    const int s = c.is_terminal() ? (c.status() == win_for(pos.side_to_move()) ? kMate : -kMate) : -evaluate(c);
    scored.push_back({s, m});
  }
  std::stable_sort(scored.begin(), scored.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
  std::vector<Move> out;
  for (const auto& sm : scored) out.push_back(sm.second);
  return out;
}

}  // namespace dobutsu
