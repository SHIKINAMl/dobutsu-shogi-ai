#include "dobutsu/search.hpp"

#include <algorithm>
#include <cstdlib>

namespace dobutsu {

namespace {

constexpr int kMaxQDepth = 8;
constexpr uint8_t kExact = 1, kLower = 2, kUpper = 3;

// 勝ち負けの点数は「根からの手数」に依存するので、置換表には「その局面からの手数」に直して入れる
int score_to_tt(int s, int ply) {
  if (s >= kMateBound) return s + ply;
  if (s <= -kMateBound) return s - ply;
  return s;
}
int score_from_tt(int s, int ply) {
  if (s >= kMateBound) return s - ply;
  if (s <= -kMateBound) return s + ply;
  return s;
}

// 決着した局面の点数（手番側から見て）。早く勝つほど高く、遅く負けるほど高い
int terminal_score(const Position& pos, int ply) {
  return pos.status() == win_for(pos.side_to_move()) ? kMate - ply : -(kMate - ply);
}

bool is_capture(const Position& pos, Move m) { return !m.is_drop() && pos.cell(m.to()) != kEmpty; }

}  // namespace

Searcher::Searcher(int tt_size_log2) : tt_(size_t(1) << tt_size_log2), tt_shift_(64 - tt_size_log2) { clear(); }

void Searcher::clear() {
  std::fill(tt_.begin(), tt_.end(), TTEntry{});
  for (auto& k : killers_) k[0] = k[1] = Move();
  for (auto& h : history_) std::fill(std::begin(h), std::end(h), 0);
}

Searcher::TTEntry* Searcher::tt_probe(uint64_t key) {
  TTEntry& e = tt_[(key * 0x9E3779B97F4A7C15ull) >> tt_shift_];
  return (e.flag != 0 && e.key == key) ? &e : nullptr;
}

void Searcher::tt_store(uint64_t key, int depth, int score, int flag, Move m, int ply) {
  TTEntry& e = tt_[(key * 0x9E3779B97F4A7C15ull) >> tt_shift_];
  if (e.flag != 0 && e.key == key && e.depth > depth) return;  // より深く読んだ結果を残す
  e.key = key;
  e.score = score_to_tt(score, ply);
  e.depth = int16_t(depth);
  e.flag = uint8_t(flag);
  e.move = uint16_t(m.id());
}

double Searcher::elapsed() const {
  return std::chrono::duration<double>(std::chrono::steady_clock::now() - start_).count();
}

void Searcher::check_limits() {
  if (opt_.node_limit && nodes_ >= opt_.node_limit) stop_ = true;
  if (opt_.time_limit > 0 && (nodes_ & 1023) == 0 && elapsed() >= opt_.time_limit) stop_ = true;
}

void Searcher::prepare(const Position& root, const std::vector<uint64_t>& history, const SearchOptions& options) {
  opt_ = options;
  if (!opt_.alphabeta) {
    // Minimax は「素の全探索」として比べたいので、ほかの工夫も切る
    opt_.use_tt = false;
    opt_.use_ordering = false;
    opt_.use_quiescence = false;
  }
  opt_.max_depth = std::clamp(opt_.max_depth, 1, kMaxPly - kMaxQDepth - 8);
  path_ = history;
  if (path_.empty() || path_.back() != root.key()) path_.push_back(root.key());
  nodes_ = 0;
  stop_ = false;
  start_ = std::chrono::steady_clock::now();
  for (auto& k : killers_) k[0] = k[1] = Move();
  for (auto& h : history_) std::fill(std::begin(h), std::end(h), 0);
}

bool Searcher::repetition_loss(const Position& child) const {
  if (opt_.repetition_limit <= 0 || child.is_terminal()) return false;
  const uint64_t k = child.key();
  return int(std::count(path_.begin(), path_.end(), k)) + 1 >= opt_.repetition_limit;
}

int Searcher::child_score(const Position& child, int depth, int ply, int alpha, int beta) {
  // 千日手になる手は、指した側（親）の負け
  if (repetition_loss(child)) return -(kMate - (ply + 1));
  path_.push_back(child.key());
  const int s = -negamax(child, depth - 1, ply + 1, -beta, -alpha);
  path_.pop_back();
  return s;
}

int Searcher::order_score(const Position& pos, Move m, Move tt_move, int ply) const {
  if (m == tt_move) return 1 << 30;  // 置換表に残っている前回の最善手
  const Color us = pos.side_to_move();
  if (!m.is_drop()) {
    const Cell captured = pos.cell(m.to());
    const PieceType mover = cell_type(pos.cell(m.from()));
    if (captured != kEmpty) {
      // 取る手: 価値の高い駒を、価値の低い駒で取る手から（MVV-LVA）
      const int victim = cell_type(captured) == LION ? 100000 : piece_value(cell_type(captured));
      const int attacker = mover == LION ? 400 : piece_value(mover);
      return (1 << 24) + victim * 8 - attacker;
    }
    if (mover == CHICK && row_of(m.to()) == goal_row(us)) return 1 << 23;  // 成る手
  }
  if (ply < kMaxPly) {
    if (m == killers_[ply][0]) return (1 << 22) + 1;  // 同じ深さで枝刈りを起こした手
    if (m == killers_[ply][1]) return 1 << 22;
  }
  return history_[us][m.id()];  // これまでに枝刈りを起こした回数（重みつき）
}

void Searcher::order_moves(const Position& pos, MoveList& ml, Move tt_move, int ply, int first) const {
  int scores[MoveList::kCapacity];
  for (int i = first; i < ml.size(); ++i) scores[i] = order_score(pos, ml[i], tt_move, ply);
  for (int i = first; i < ml.size(); ++i) {
    int best = i;
    for (int j = i + 1; j < ml.size(); ++j)
      if (scores[j] > scores[best]) best = j;
    std::swap(ml[i], ml[best]);
    std::swap(scores[i], scores[best]);
  }
}

void Searcher::update_quiet_stats(const Position& pos, Move m, int depth, int ply) {
  if (ply < kMaxPly && !(killers_[ply][0] == m)) {
    killers_[ply][1] = killers_[ply][0];
    killers_[ply][0] = m;
  }
  int& h = history_[pos.side_to_move()][m.id()];
  h += depth * depth;
  if (h > (1 << 20)) {
    for (auto& row : history_)
      for (int& v : row) v /= 2;
  }
}

int Searcher::negamax(const Position& pos, int depth, int ply, int alpha, int beta) {
  ++nodes_;
  check_limits();
  if (stop_) return 0;
  if (pos.status() != Status::ONGOING) return terminal_score(pos, ply);
  if (depth <= 0 || ply >= kMaxPly - kMaxQDepth - 2) {
    return opt_.use_quiescence ? quiesce(pos, ply, alpha, beta, 0) : evaluate(pos, opt_.weights);
  }

  const int alpha_orig = alpha;
  Move tt_move;
  if (opt_.use_tt) {
    if (const TTEntry* e = tt_probe(pos.key())) {
      tt_move = Move::from_id(e->move);
      if (e->depth >= depth) {
        const int s = score_from_tt(e->score, ply);
        if (e->flag == kExact) return s;
        if (e->flag == kLower) alpha = std::max(alpha, s);
        if (e->flag == kUpper) beta = std::min(beta, s);
        if (alpha >= beta) return s;
      }
    }
  }

  MoveList ml;
  pos.generate_moves(ml);
  if (ml.empty()) return -(kMate - ply);  // 動かせる手がない（実戦ではまず起きない）→ 負け扱い
  if (opt_.use_ordering) order_moves(pos, ml, tt_move, ply);

  int best = -kInfinity;
  Move best_move = ml[0];
  for (int i = 0; i < ml.size(); ++i) {
    const Move m = ml[i];
    const Position child = pos.after(m);
    const int s = opt_.alphabeta ? child_score(child, depth, ply, alpha, beta)
                                 : child_score(child, depth, ply, -kInfinity, kInfinity);
    if (stop_) return 0;
    if (s > best) {
      best = s;
      best_move = m;
    }
    if (opt_.alphabeta) {
      alpha = std::max(alpha, s);
      if (alpha >= beta) {  // βカット: 相手はこの局面を選ばないので、残りの手は読まなくてよい
        if (!is_capture(pos, m)) update_quiet_stats(pos, m, depth, ply);
        break;
      }
    }
  }

  if (opt_.use_tt) {
    const int flag = best <= alpha_orig ? kUpper : (best >= beta ? kLower : kExact);
    tt_store(pos.key(), depth, best, flag, best_move, ply);
  }
  return best;
}

int Searcher::quiesce(const Position& pos, int ply, int alpha, int beta, int qdepth) {
  ++nodes_;
  check_limits();
  if (stop_) return 0;
  if (pos.status() != Status::ONGOING) return terminal_score(pos, ply);

  // 「何もしない（取り合いをやめる）」ときの評価値
  const int stand = evaluate(pos, opt_.weights);
  if (stand >= kKnownWin - 1 || stand <= -kKnownWin) return stand;
  if (qdepth >= kMaxQDepth || ply >= kMaxPly - 2) return stand;
  if (stand >= beta) return stand;
  alpha = std::max(alpha, stand);

  MoveList all, captures;
  pos.generate_moves(all);
  for (Move m : all)
    if (is_capture(pos, m)) captures.push(m);
  order_moves(pos, captures, Move(), ply);

  int best = stand;
  for (int i = 0; i < captures.size(); ++i) {
    const Position child = pos.after(captures[i]);
    const int s = -quiesce(child, ply + 1, -beta, -alpha, qdepth + 1);
    if (stop_) return 0;
    best = std::max(best, s);
    alpha = std::max(alpha, s);
    if (alpha >= beta) break;
  }
  return best;
}

std::vector<Move> Searcher::extract_pv(const Position& root, Move first, int max_len) {
  std::vector<Move> pv{first};
  if (!opt_.use_tt) return pv;
  Position p = root.after(first);
  std::vector<uint64_t> seen{root.key(), p.key()};
  while (int(pv.size()) < max_len && !p.is_terminal()) {
    const TTEntry* e = tt_probe(p.key());
    if (!e) break;
    const Move m = Move::from_id(e->move);
    if (!m.is_valid() || !p.is_legal(m)) break;
    pv.push_back(m);
    p = p.after(m);
    if (std::find(seen.begin(), seen.end(), p.key()) != seen.end()) break;
    seen.push_back(p.key());
  }
  return pv;
}

SearchResult Searcher::search(const Position& root, const std::vector<uint64_t>& history,
                              const SearchOptions& options) {
  prepare(root, history, options);
  SearchResult res;

  MoveList root_moves;
  root.generate_moves(root_moves);
  if (root_moves.empty()) {
    res.score = root.is_terminal() ? terminal_score(root, 0) : -kMate;
    res.seconds = elapsed();
    return res;
  }
  if (opt_.use_ordering) order_moves(root, root_moves, Move(), 0);
  res.best_move = root_moves[0];

  // 反復深化: 深さ 1, 2, 3, ... と順に読む。時間切れになったら、最後に読み切った深さの結果を使う
  for (int depth = 1; depth <= opt_.max_depth; ++depth) {
    int alpha = -kInfinity;
    int best = -kInfinity;
    Move best_move;
    for (int i = 0; i < root_moves.size(); ++i) {
      const Move m = root_moves[i];
      const int s = child_score(root.after(m), depth, 0, opt_.alphabeta ? alpha : -kInfinity, kInfinity);
      if (stop_) break;
      if (s > best) {
        best = s;
        best_move = m;
      }
      if (opt_.alphabeta) alpha = std::max(alpha, s);
    }
    if (stop_) {
      res.stopped = true;
      if (res.depth == 0 && best_move.is_valid()) {  // 深さ1も読み切れなかった
        res.best_move = best_move;
        res.score = best;
        res.pv = {best_move};
      }
      break;
    }

    res.best_move = best_move;
    res.score = best;
    res.depth = depth;
    if (opt_.use_tt) tt_store(root.key(), depth, best, kExact, best_move, 0);
    res.pv = extract_pv(root, best_move, depth);

    // 次の深さでは、今回の最善手から読む
    if (opt_.use_ordering) {
      const Move* it = std::find(root_moves.begin(), root_moves.end(), best_move);
      const int idx = int(it - root_moves.begin());
      for (int i = idx; i > 0; --i) std::swap(root_moves[i], root_moves[i - 1]);
    }

    if (std::abs(best) >= kMateBound) break;  // 勝ち負けを読み切った
    if (opt_.time_limit > 0 && elapsed() > opt_.time_limit * 0.5) break;  // 次の深さは間に合わない見込み
    if (opt_.node_limit && nodes_ >= opt_.node_limit) break;
  }

  res.nodes = nodes_;
  res.seconds = elapsed();
  return res;
}

std::vector<RootMoveScore> Searcher::analyze(const Position& root, const std::vector<uint64_t>& history, int depth,
                                             const SearchOptions& options) {
  prepare(root, history, options);
  MoveList root_moves;
  root.generate_moves(root_moves);
  std::vector<RootMoveScore> done;
  // 浅い深さから順に読み、置換表を温めてから深く読む。どの手も窓を広くとり、正確な値を求める
  for (int d = 1; d <= std::max(1, std::min(depth, opt_.max_depth)); ++d) {
    std::vector<RootMoveScore> cur;
    for (int i = 0; i < root_moves.size(); ++i) {
      const int s = child_score(root.after(root_moves[i]), d, 0, -kInfinity, kInfinity);
      if (stop_) break;
      cur.push_back({root_moves[i], s});
    }
    if (stop_) break;
    done = std::move(cur);
  }
  std::stable_sort(done.begin(), done.end(),
                   [](const RootMoveScore& a, const RootMoveScore& b) { return a.score > b.score; });
  return done;
}

}  // namespace dobutsu
