// 京都将棋の探索（Minimax と AlphaBeta）。しくみは動物将棋の探索（dobutsu/search.hpp）と同じ:
//   negamax 形式、αβ枝刈り + 反復深化 + 置換表 + 手の並べ替え + 静止探索
// 違うところ: 王手があるので、詰み（合法手なし）を負けとし、静止探索では王手を受ける手もすべて読む。
#pragma once

#include <chrono>
#include <cstdint>
#include <vector>

#include "kyoto/eval.hpp"
#include "kyoto/position.hpp"

namespace kyoto {

struct SearchOptions {
  int max_depth = 64;
  double time_limit = 0.0;     // 秒。0 なら無制限
  uint64_t node_limit = 0;     // 0 なら無制限
  bool alphabeta = true;       // false: 枝刈りなしの Minimax（置換表・静止探索も使わない）
  bool use_tt = true;
  bool use_ordering = true;
  bool use_quiescence = true;
  int repetition_limit = 3;
};

struct SearchResult {
  Move best_move;
  int score = 0;
  int depth = 0;
  uint64_t nodes = 0;
  double seconds = 0.0;
  std::vector<Move> pv;
  bool stopped = false;
};

struct RootMoveScore {
  Move move;
  int score;
};

class Searcher {
 public:
  explicit Searcher(int tt_size_log2 = 20);

  SearchResult search(const Position& root, const std::vector<uint64_t>& history, const SearchOptions& options);
  std::vector<RootMoveScore> analyze(const Position& root, const std::vector<uint64_t>& history, int depth,
                                     const SearchOptions& options);
  void clear();

 private:
  struct TTEntry {
    uint64_t key = 0;
    int32_t score = 0;
    int16_t depth = -1;
    uint8_t flag = 0;
    uint8_t pad = 0;
    uint16_t move = 0xFFFF;
  };
  static constexpr int kMaxPly = 128;

  void prepare(const Position& root, const std::vector<uint64_t>& history, const SearchOptions& options);
  int negamax(const Position& pos, int depth, int ply, int alpha, int beta);
  int quiesce(const Position& pos, int ply, int alpha, int beta, int qdepth);
  int child_score(const Position& child, int depth, int ply, int alpha, int beta);
  bool repetition_loss(const Position& child) const;
  void order_moves(const Position& pos, MoveList& ml, Move tt_move, int ply) const;
  int order_score(const Position& pos, Move m, Move tt_move, int ply) const;
  void update_quiet_stats(const Position& pos, Move m, int depth, int ply);
  void check_limits();
  double elapsed() const;

  TTEntry* tt_probe(uint64_t key);
  void tt_store(uint64_t key, int depth, int score, int flag, Move m, int ply);
  std::vector<Move> extract_pv(const Position& root, Move first, int max_len);

  std::vector<TTEntry> tt_;
  int tt_shift_;
  SearchOptions opt_;
  std::vector<uint64_t> path_;
  uint64_t nodes_ = 0;
  bool stop_ = false;
  std::chrono::steady_clock::time_point start_;
  Move killers_[kMaxPly][2];
  int history_[2][kNumActions] = {};
};

}  // namespace kyoto
