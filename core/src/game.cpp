#include "dobutsu/game.hpp"

#include <algorithm>
#include <stdexcept>

namespace dobutsu {

Game::Game(Position start, int repetition_limit) : repetition_limit_(repetition_limit) {
  positions_.push_back(start);
  keys_.push_back(start.key());
  update_result();
}

int Game::repetition_count(uint64_t key) const {
  return int(std::count(keys_.begin(), keys_.end(), key));
}

bool Game::would_lose_by_repetition(Move m) const {
  if (repetition_limit_ <= 0) return false;
  const Position next = position().after(m);
  if (next.is_terminal()) return false;  // キャッチ・トライの決着が優先
  return repetition_count(next.key()) + 1 >= repetition_limit_;
}

void Game::play(Move m) {
  if (is_over()) throw std::invalid_argument("game is already over");
  if (!position().is_legal(m)) throw std::invalid_argument("illegal move: " + m.to_string());
  positions_.push_back(position().after(m));
  keys_.push_back(position().key());
  moves_.push_back(m);
  update_result();
}

void Game::undo() {
  if (moves_.empty()) throw std::logic_error("no move to undo");
  positions_.pop_back();
  keys_.pop_back();
  moves_.pop_back();
  update_result();
}

void Game::update_result() {
  const Position& pos = position();
  const Status s = pos.status();
  if (s != Status::ONGOING) {
    result_ = s;
    // 負けた側のライオンがいなければキャッチ、そうでなければトライ
    const Color loser = s == Status::SENTE_WIN ? GOTE : SENTE;
    reason_ = pos.lion_square(loser) < 0 ? EndReason::CATCH : EndReason::TRY;
    return;
  }
  if (repetition_limit_ > 0 && !moves_.empty() && repetition_count(keys_.back()) >= repetition_limit_) {
    // 今の局面を作ったのは、手番ではない側
    result_ = win_for(pos.side_to_move());
    reason_ = EndReason::REPETITION;
    return;
  }
  result_ = Status::ONGOING;
  reason_ = EndReason::NONE;
}

}  // namespace dobutsu
