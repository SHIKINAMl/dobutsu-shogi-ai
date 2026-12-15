// 純粋な MCTS（ネットを使わない）で1手を選ぶ。
//
// 木の扱い（PUCT・MCTS-Solver・千日手）は強化学習AIと同じ BatchMCTS（mcts.hpp）を使い、
// ネットの代わりに次のように葉を評価する。
//   方策：すべての手を同じ確率とする（ロジットをすべて 0 にする）
//   価値：葉の局面から、両者がでたらめに指して終局まで進める（プレイアウト）。これを playouts 回くり返し、
//         葉の手番側から見た勝ち 1・負け -1・決着がつかない（max_plies 手を超えた）0 の平均を価値とする
// ネットの「直感」がない分、何が良い手かを、でたらめな対局の勝率だけから見つける。
#pragma once

#include <algorithm>
#include <chrono>
#include <random>
#include <stdexcept>
#include <vector>

#include "rl/az_player.hpp"
#include "rl/mcts.hpp"

namespace rl {

// pos から、両者がでたらめに指して終局まで進める。pos の手番側から見た結果（1・-1・0）を返す
template <class G>
double random_playout(typename G::Position pos, std::mt19937_64& rng, int max_plies) {
  const Color me = pos.side_to_move();
  for (int ply = 0; ply < max_plies; ++ply) {
    bool ended = false;
    const double v = terminal_value(pos, ended);
    if (ended) return pos.side_to_move() == me ? v : -v;
    const typename G::MoveList ml = pos.legal_moves();
    if (ml.size() == 0) return pos.side_to_move() == me ? -1.0 : 1.0;
    pos = pos.after(ml[std::uniform_int_distribution<int>(0, int(ml.size()) - 1)(rng)]);
  }
  return 0.0;
}

template <class G>
AZMove<G> pure_mcts_search(const typename G::Position& pos, const std::vector<uint64_t>& history, int simulations,
                           uint64_t seed = 0, double time_limit = 0.0, bool solver = true, int playouts = 4,
                           int max_plies = 200) {
  if (pos.legal_moves().size() == 0) throw std::invalid_argument("no legal move");
  MCTSConfig cfg;
  cfg.solver = solver;
  BatchMCTS<G> m(1, cfg, seed);
  m.set_root(0, pos, history);
  m.begin({0}, std::max(1, simulations), false);
  std::mt19937_64 rng(seed ^ 0x9e3779b97f4a7c15ULL);
  std::vector<float> obs, logits(G::kNumActions, 0.0f), values(1);
  using clock = std::chrono::steady_clock;
  const auto t0 = clock::now();
  while (m.has_active()) {
    const int n = m.gather(obs);
    if (n == 0) continue;
    double sum = 0;
    for (int i = 0; i < playouts; ++i) sum += random_playout<G>(m.pending_position(0), rng, max_plies);
    values[0] = float(sum / std::max(1, playouts));
    m.scatter(logits.data(), values.data());
    if (time_limit > 0 && m.root(0).expanded &&
        std::chrono::duration<double>(clock::now() - t0).count() >= time_limit)
      break;
  }
  m.take_finished();
  if (!m.root(0).expanded) throw std::logic_error("root is terminal");
  const int i = m.choose(0, 0.0);
  const auto* e = m.root_edges(0);
  AZMove<G> r;
  r.move = e[i].move;
  r.q = m.root_q(0);
  r.visits = std::max(1, int(m.root(0).n_sum));
  r.visit_share = r.visits > 0 ? e[i].n / r.visits : 0.0;
  r.pv.push_back(e[i].move);
  r.proof = m.root(0).proof;
  r.dist = m.root(0).dist;
  return r;
}

}  // namespace rl
