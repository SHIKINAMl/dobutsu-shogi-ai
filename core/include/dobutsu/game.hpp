// 1局分の進行（棋譜と、手順に依存する千日手の判定）
#pragma once

#include <vector>

#include "dobutsu/position.hpp"

namespace dobutsu {

enum class EndReason : uint8_t { NONE, CATCH, TRY, REPETITION };

class Game {
 public:
  // repetition_limit: 同じ局面がこの回数目に現れたら、その局面を作った側の負け（0 なら千日手なし）
  explicit Game(Position start = Position::initial(), int repetition_limit = 3);

  const Position& position() const { return positions_.back(); }
  const Position& start_position() const { return positions_.front(); }
  const std::vector<Move>& moves() const { return moves_; }
  // 開始局面から今の局面までの局面キー（探索で千日手を判定するのに使う）
  const std::vector<uint64_t>& keys() const { return keys_; }
  int ply() const { return int(moves_.size()); }
  int repetition_limit() const { return repetition_limit_; }

  Status result() const { return result_; }
  EndReason end_reason() const { return reason_; }
  bool is_over() const { return result_ != Status::ONGOING; }

  // 合法でない手や、終局後の手は std::invalid_argument
  void play(Move m);
  void undo();  // 1手戻す（打つ手がなければ std::logic_error）

  // これまでに局面 key が現れた回数（今の局面を含む）
  int repetition_count(uint64_t key) const;
  // 手 m を指すと、その手を指した側が千日手で負けになるか
  bool would_lose_by_repetition(Move m) const;

 private:
  void update_result();

  std::vector<Position> positions_;  // positions_[0] が開始局面
  std::vector<uint64_t> keys_;
  std::vector<Move> moves_;
  int repetition_limit_;
  Status result_ = Status::ONGOING;
  EndReason reason_ = EndReason::NONE;
};

}  // namespace dobutsu
