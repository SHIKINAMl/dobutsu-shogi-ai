// 学習したネット（net.hpp）と MCTS（mcts.hpp）で1手を選ぶ。
// ブラウザ版（WebAssembly）とローカル版のサーバーで、AlphaZero型のAIとして使う。
#pragma once

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <stdexcept>
#include <vector>

#include "rl/mcts.hpp"
#include "rl/net.hpp"

namespace rl {

template <class G>
struct AZMove {
  typename G::Move move;
  double q = 0.0;                 // 手番側から見た root の平均価値（-1〜1）
  int visits = 0;                 // root の訪問回数
  double visit_share = 0.0;       // 選んだ手の訪問回数の割合
  std::vector<typename G::Move> pv;  // 最多訪問の手をたどった読み筋（root の手だけのことがある）
  int proof = 0;                  // solver: 手番側から見て 1 = 勝ちが確定、-1 = 負けが確定、0 = 未確定
  int dist = 0;                   // solver: 確定したときの、決着までの手数
};

// 局面 pos で simulations 回読み、最も多く読んだ手を返す（ノイズなし・温度 0）。
// history は開始局面から pos までの局面キー（pos を含む）。千日手の判定に使う。
// simulations が 1 なら、読まずにネットの方策がいちばん高い手を選ぶ。
// time_limit（秒）が正なら、その時間を過ぎたところで読むのをやめる（simulations は上限になる）。
// 1回の読みが終わるごとに時間を見るので、木の数値はいつも読み終わった状態で止まる。
// solver が true なら MCTS-Solver を使う（勝ち負けが確定したら読むのをやめ、最短の勝ち・最長の粘りを選ぶ。mcts.hpp）。
template <class G>
AZMove<G> az_search(const PolicyValueNet& net, const typename G::Position& pos, const std::vector<uint64_t>& history,
                    int simulations, uint64_t seed = 0, double time_limit = 0.0, bool solver = true) {
  const NetShape& s = net.shape();
  if (s.num_actions != G::kNumActions || s.planes * s.cells() != obs_size<G>())
    throw std::invalid_argument("the network was trained for a different game");
  if (pos.legal_moves().size() == 0) throw std::invalid_argument("no legal move");
  MCTSConfig cfg;
  cfg.solver = solver;
  BatchMCTS<G> m(1, cfg, seed);
  m.set_root(0, pos, history);
  m.begin({0}, std::max(1, simulations), false);
  std::vector<float> obs, logits, values;
  using clock = std::chrono::steady_clock;
  const auto t0 = clock::now();
  while (m.has_active()) {
    const int n = m.gather(obs);
    if (n == 0) continue;
    logits.resize(size_t(n) * G::kNumActions);
    values.resize(n);
    net.forward_batch(obs.data(), n, logits.data(), values.data());
    m.scatter(logits.data(), values.data());
    if (time_limit > 0 && m.root(0).expanded &&
        std::chrono::duration<double>(clock::now() - t0).count() >= time_limit)
      break;
  }
  m.take_finished();
  if (!m.root(0).expanded) {  // root が終局（ここには来ないはず）
    throw std::logic_error("root is terminal");
  }
  const int i = m.choose(0, 0.0);
  const auto* e = m.root_edges(0);
  AZMove<G> r;
  r.move = e[i].move;
  r.q = m.root_q(0);
  r.visits = std::max(1, int(m.root(0).n_sum));  // root を展開した時点で確定したときも、ネットは1回使っている
  r.visit_share = r.visits > 0 ? e[i].n / r.visits : 0.0;
  r.pv.push_back(e[i].move);
  r.proof = m.root(0).proof;
  r.dist = m.root(0).dist;
  return r;
}

}  // namespace rl
