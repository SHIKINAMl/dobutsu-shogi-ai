#include "kyoto/search.hpp"

#include <algorithm>
#include <cstdlib>

namespace kyoto {

namespace {

constexpr int kMaxQDepth = 6;
constexpr uint8_t kExact = 1, kLower = 2, kUpper = 3;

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
  if (e.flag != 0 && e.key == key && e.depth > depth) return;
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
  if (opt_.time_limit > 0 && (nodes_ & 255) == 0 && elapsed() >= opt_.time_limit) stop_ = true;
}

void Searcher::prepare(const Position& root, const std::vector<uint64_t>& history, const SearchOptions& options) {
  opt_ = options;
  if (!opt_.alphabeta) {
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
  if (opt_.repetition_limit <= 0) return false;
  const uint64_t k = child.key();
  return int(std::count(path_.begin(), path_.end(), k)) + 1 >= opt_.repetition_limit;
}

int Searcher::child_score(const Position& child, int depth, int ply, int alpha, int beta) {
  if (repetition_loss(child)) return -(kMate - (ply + 1));  // 千日手になる手は、指した側の負け
  path_.push_back(child.key());
  const int s = -negamax(child, depth - 1, ply + 1, -beta, -alpha);
  path_.pop_back();
  return s;
}

int Searcher::order_score(const Position& pos, Move m, Move tt_move, int ply) const {
  if (m == tt_move) return 1 << 30;
  const Color us = pos.side_to_move();
  if (!m.is_drop()) {
    const Cell captured = pos.cell(m.to());
    if (captured != kEmpty) {  // MVV-LVA
      const Face mover = cell_face(pos.cell(m.from()));
      const int attacker = mover == KING ? 600 : face_value(mover);
      return (1 << 24) + face_value(cell_face(captured)) * 8 - attacker;
    }
  }
  if (ply < kMaxPly) {
    if (m == killers_[ply][0]) return (1 << 22) + 1;
    if (m == killers_[ply][1]) return 1 << 22;
  }
  // 打つ手は数が多いので、盤上の手より少し後ろに回す
  return history_[us][m.id()] - (m.is_drop() ? 1 : 0);
}

void Searcher::order_moves(const Position& pos, MoveList& ml, Move tt_move, int ply) const {
  static thread_local int scores[MoveList::kCapacity];
  for (int i = 0; i < ml.size(); ++i) scores[i] = order_score(pos, ml[i], tt_move, ply);
  for (int i = 0; i < ml.size(); ++i) {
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
  if (depth <= 0 || ply >= kMaxPly - kMaxQDepth - 2) {
    if (opt_.use_quiescence) return quiesce(pos, ply, alpha, beta, 0);
    MoveList ml;
    pos.generate_moves(ml);
    return ml.empty() ? -(kMate - ply) : evaluate(pos);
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
  if (ml.empty()) return -(kMate - ply);  // 詰み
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
      if (alpha >= beta) {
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

  MoveList all;
  pos.generate_moves(all);
  if (all.empty()) return -(kMate - ply);  // 詰み

  const bool check = pos.in_check();
  MoveList cand;
  int best = -kInfinity;
  if (check) {
    // 王手をかけられているときは「何もしない」を選べないので、受ける手をすべて読む
    if (qdepth >= kMaxQDepth || ply >= kMaxPly - 2) return evaluate(pos);
    cand = all;
  } else {
    const int stand = evaluate(pos);
    if (qdepth >= kMaxQDepth || ply >= kMaxPly - 2 || stand >= beta) return stand;
    alpha = std::max(alpha, stand);
    best = stand;
    for (Move m : all)
      if (is_capture(pos, m)) cand.push(m);
  }
  order_moves(pos, cand, Move(), ply);

  for (int i = 0; i < cand.size(); ++i) {
    const int s = -quiesce(pos.after(cand[i]), ply + 1, -beta, -alpha, qdepth + 1);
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
  while (int(pv.size()) < max_len) {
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
    res.score = -kMate;
    res.seconds = elapsed();
    return res;
  }
  if (opt_.use_ordering) order_moves(root, root_moves, Move(), 0);
  res.best_move = root_moves[0];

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
      if (res.depth == 0 && best_move.is_valid()) {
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

    if (opt_.use_ordering) {
      const Move* it = std::find(root_moves.begin(), root_moves.end(), best_move);
      for (int i = int(it - root_moves.begin()); i > 0; --i) std::swap(root_moves[i], root_moves[i - 1]);
    }

    if (std::abs(best) >= kMateBound) break;
    if (opt_.time_limit > 0 && elapsed() > opt_.time_limit * 0.4) break;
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

}  // namespace kyoto
