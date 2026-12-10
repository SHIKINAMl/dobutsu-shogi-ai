// 探索（Minimax と AlphaBeta）
//
// どちらも negamax 形式（「相手にとっての最善 = 自分にとっての最悪」を符号反転で1つの関数にまとめる）。
//   Minimax  : 深さを決めて全部の手を読む。枝刈りなし
//   AlphaBeta: αβ枝刈り + 反復深化 + 置換表 + 手の並べ替え + 静止探索
// 各機能は SearchOptions で個別にオン/オフでき、探索局面数の比較に使える。
#pragma once

#include <chrono>
#include <cstdint>
#include <vector>

#include "dobutsu/eval.hpp"
#include "dobutsu/position.hpp"

namespace dobutsu {

struct SearchOptions {
  int max_depth = 64;          // 読む深さの上限
  double time_limit = 0.0;     // 秒。0 なら無制限（max_depth まで読む）
  uint64_t node_limit = 0;     // 探索局面数の上限。0 なら無制限
  bool alphabeta = true;       // false: 枝刈りなしの Minimax（置換表・静止探索も使わない）
  bool use_tt = true;          // 置換表
  bool use_ordering = true;    // 手の並べ替え
  bool use_quiescence = true;  // 静止探索（末端で駒の取り合いだけ読み進める）
  int repetition_limit = 3;    // 千日手: 同じ局面がこの回数目で、作った側の負け（0 で無効）
  EvalWeights weights{};
};

struct SearchResult {
  Move best_move;              // 合法手がなければ無効な手
  int score = 0;               // 手番側から見た評価値
  int depth = 0;               // 読み切った深さ
  uint64_t nodes = 0;          // 探索した局面数
  double seconds = 0.0;
  std::vector<Move> pv;        // 読み筋（最善手順）
  bool stopped = false;        // 時間・局面数の上限で打ち切った
};

struct RootMoveScore {
  Move move;
  int score;                   // その手を指したときの評価値（手番側から見て）
};

class Searcher {
 public:
  // 置換表のエントリ数 = 2^tt_size_log2（1エントリ16バイト。20 なら 16MB）
  explicit Searcher(int tt_size_log2 = 20);

  // history: 開始局面から root までの局面キー（千日手の判定用）。空でもよい
  SearchResult search(const Position& root, const std::vector<uint64_t>& history, const SearchOptions& options);

  // 合法手それぞれの評価値を、深さ depth で正確に求める（解説・強さ調整用）。評価値の高い順
  std::vector<RootMoveScore> analyze(const Position& root, const std::vector<uint64_t>& history, int depth,
                                     const SearchOptions& options);

  void clear();  // 置換表と手の並べ替えの記憶を消す

 private:
  struct TTEntry {
    uint64_t key = 0;
    int32_t score = 0;
    int16_t depth = -1;
    uint8_t flag = 0;   // 0: 空, 1: 正確な値, 2: 下限, 3: 上限
    uint8_t pad = 0;
    uint16_t move = 0xFFFF;
  };
  static constexpr int kMaxPly = 128;

  void prepare(const Position& root, const std::vector<uint64_t>& history, const SearchOptions& options);
  int negamax(const Position& pos, int depth, int ply, int alpha, int beta);
  int quiesce(const Position& pos, int ply, int alpha, int beta, int qdepth);
  int child_score(const Position& child, int depth, int ply, int alpha, int beta);
  bool repetition_loss(const Position& child) const;
  void order_moves(const Position& pos, MoveList& ml, Move tt_move, int ply, int first = 0) const;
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
  std::vector<uint64_t> path_;  // 開始局面から今の局面までの局面キー
  uint64_t nodes_ = 0;
  bool stop_ = false;
  std::chrono::steady_clock::time_point start_;
  Move killers_[kMaxPly][2];
  int history_[2][kNumActions] = {};
};

}  // namespace dobutsu
