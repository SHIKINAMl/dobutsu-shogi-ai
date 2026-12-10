// 京都将棋の1局分の進行（棋譜と、手順に依存する千日手の判定）
#pragma once

#include <vector>

#include "kyoto/position.hpp"

namespace kyoto {

enum class EndReason : uint8_t { NONE, CHECKMATE, REPETITION };

class Game {
 public:
  // repetition_limit: 同じ局面がこの回数目に現れたら、その局面を作った側の負け（0 なら千日手なし）
  explicit Game(Position start = Position::initial(), int repetition_limit = 3);

  const Position& position() const { return positions_.back(); }
  const Position& start_position() const { return positions_.front(); }
  const std::vector<Position>& positions() const { return positions_; }
  const std::vector<Move>& moves() const { return moves_; }
  const std::vector<uint64_t>& keys() const { return keys_; }
  int ply() const { return int(moves_.size()); }
  int repetition_limit() const { return repetition_limit_; }

  Status result() const { return result_; }
  EndReason end_reason() const { return reason_; }
  bool is_over() const { return result_ != Status::ONGOING; }

  void play(Move m);  // 合法でない手や、終局後の手は std::invalid_argument
  void undo();        // 打つ手がなければ std::logic_error

  int repetition_count(uint64_t key) const;
  bool would_lose_by_repetition(Move m) const;

 private:
  void update_result();

  std::vector<Position> positions_;
  std::vector<uint64_t> keys_;
  std::vector<Move> moves_;
  int repetition_limit_;
  Status result_ = Status::ONGOING;
  EndReason reason_ = EndReason::NONE;
};

}  // namespace kyoto
