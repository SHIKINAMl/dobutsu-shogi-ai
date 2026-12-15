// AlphaZero型の MCTS（PUCT）を C++ で。たくさんの探索木をまとめて進める。
//
// ネットワークの計算は Python（PyTorch・GPU）に任せ、木の操作だけをここで行う。1回の探索は次のくり返し:
//   gather():  各木の root から PUCT で葉まで下り、まだ評価していない葉の入力をまとめて返す
//              （終局の葉はその場で値を戻す）
//   scatter(): ネットが返した方策のロジットと価値で葉を展開し、値を root まで戻す
// 各木から一度に1つの葉しか選ばないので、virtual loss は要らない。
// 木ごとに読み終わる時期は違ってよい。begin() で読む対象に加え、読み終わった木は take_finished() で受け取る。
// 自己対戦では、読み終わった木からすぐ手を指して次の探索を始める（全部の木がそろうのを待たない）。
// こうすると、ネットに一度に送る局面の数が、いつも同時に進める対局の数に近くなる。
//
// 値はすべて「その局面の手番側から見て」-1〜1。千日手は、対局の履歴（root を含む局面キー）と
// 木の中の手順を合わせて数え、同じ局面が repetition_limit 回目に現れたら、その局面を作った側の負け。
//
// Python の参照実装 python/dobutsu/rl/mcts_ref.py と同じ計算をする（同じ評価なら訪問回数も一致する）。
//
// MCTSConfig::solver を true にすると、MCTS-Solver（勝ち負けが確定した局面を、平均の値ではなく確定した値として扱う）になる:
//   - 局面を展開したとき、すべての子局面を作って終局かどうかを調べる（1手で勝てる手・負ける手がすぐ分かる）
//   - 子のどれかが「相手の負けで確定」なら自分の勝ちで確定、子がすべて「相手の勝ちで確定」なら自分の負けで確定。
//     決着までの手数（dist）も一緒に持つ（勝ちは最短、負けは最長）
//   - 確定した局面は、それより下を読まず、確定した値（±1）を戻す。PUCT の Q にも確定した値を使う
//   - root の勝ちが確定したら読むのをやめ、最短の勝ちを選ぶ。負けが確定したときは、ふつうに読んで訪問回数で選ぶ
//     （確定した手数は「見つけた勝ち筋」の長さで、最短とは限らないので、最長で粘る手の目安には使えない。
//      動物将棋で試すと、手数で選ぶより訪問回数で選ぶほうが、完全解析の「最長で粘る手」と合った）
//   - root では、相手の勝ちが確定した手を、ほかに望みのある手があれば選ばない（choose の説明）
// 学習（自己対戦）では使わず、対局（az_search）で使う。参照実装と同じ計算になるのは solver が false のとき。
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <random>
#include <stdexcept>
#include <thread>
#include <unordered_map>
#include <vector>

#include "dobutsu/position.hpp"
#include "kyoto/position.hpp"

namespace rl {

using dobutsu::Color;
using dobutsu::GOTE;
using dobutsu::SENTE;
using dobutsu::Status;

// ---- ゲームごとの違い ----
// 入力の平面: 自分の駒（種類ごと）→ 相手の駒 → 自分の持ち駒（枚数 / 最大枚数）→ 相手の持ち駒。
// マスの中身は「1 + 駒の種類 + 種類数 × 手番」なので、手番側から見た向きにそろえた局面では
// 「マスの中身 - 1」がそのまま平面の番号になる。
struct DobutsuTraits {
  using Position = dobutsu::Position;
  using Move = dobutsu::Move;
  using MoveList = dobutsu::MoveList;
  static constexpr int kRows = dobutsu::kRows, kCols = dobutsu::kCols, kSquares = dobutsu::kSquares;
  static constexpr int kPieceKinds = dobutsu::kPieceTypes;  // 盤上の駒の種類（平面の数）
  static constexpr int kHandKinds = dobutsu::kHandTypes;
  static constexpr int kHandMax = 2;
  static constexpr int kNumActions = dobutsu::kNumActions;
  static int hand(const Position& p, Color c, int k) { return p.hand(c, dobutsu::PieceType(k)); }
};

struct KyotoTraits {
  using Position = kyoto::Position;
  using Move = kyoto::Move;
  using MoveList = kyoto::MoveList;
  static constexpr int kRows = kyoto::kRows, kCols = kyoto::kCols, kSquares = kyoto::kSquares;
  static constexpr int kPieceKinds = kyoto::kFaces;
  static constexpr int kHandKinds = kyoto::kHandKinds;
  static constexpr int kHandMax = 2;
  static constexpr int kNumActions = kyoto::kNumActions;
  static int hand(const Position& p, Color c, int k) { return p.hand(c, k); }
};

template <class G>
constexpr int planes() { return 2 * G::kPieceKinds + 2 * G::kHandKinds; }
template <class G>
constexpr int obs_size() { return planes<G>() * G::kSquares; }

// 局面を (planes, rows, cols) の float 配列に書き込む（手番側から見た向き）。python の encoding.encode と同じ
template <class G>
void encode(const typename G::Position& pos, float* out) {
  const typename G::Position p = pos.side_to_move() == GOTE ? pos.rotated() : pos;
  std::fill(out, out + obs_size<G>(), 0.0f);
  for (int sq = 0; sq < G::kSquares; ++sq) {
    const int c = p.cell(sq);
    if (c != 0) out[(c - 1) * G::kSquares + sq] = 1.0f;
  }
  const int base = 2 * G::kPieceKinds;
  for (int k = 0; k < G::kHandKinds; ++k) {
    const float mine = float(G::hand(p, SENTE, k)) / G::kHandMax;
    const float theirs = float(G::hand(p, GOTE, k)) / G::kHandMax;
    std::fill(out + (base + k) * G::kSquares, out + (base + k + 1) * G::kSquares, mine);
    std::fill(out + (base + G::kHandKinds + k) * G::kSquares, out + (base + G::kHandKinds + k + 1) * G::kSquares,
              theirs);
  }
}

// 手の番号を盤の 180 度回転に合わせて付け替える（2回で元に戻る）。打つ手の駒の種類はそのまま
template <class G>
constexpr int rotate_action(int a) {
  int from = a / G::kSquares, to = a % G::kSquares;
  if (from < G::kSquares) from = G::kSquares - 1 - from;
  return from * G::kSquares + (G::kSquares - 1 - to);
}

// 局面 pos での手 m の行動番号（手番側から見た向き）
template <class G>
int move_to_action(const typename G::Position& pos, typename G::Move m) {
  return pos.side_to_move() == GOTE ? rotate_action<G>(m.id()) : m.id();
}

template <class G>
typename G::Move action_to_move(const typename G::Position& pos, int a) {
  return G::Move::from_id(pos.side_to_move() == GOTE ? rotate_action<G>(a) : a);
}

struct MCTSConfig {
  double c_puct = 1.5;
  double fpu_reduction = 0.2;   // まだ読んでいない手の価値 = その局面の平均価値 - これ
  double dirichlet_alpha = 0.6;
  double noise_fraction = 0.25;
  int repetition_limit = 3;
  bool solver = false;          // MCTS-Solver（上の説明）
};

// 終局なら、手番側から見た価値（勝ち 1・負け -1）。続いていれば 0 を返し、ended を false にする
template <class P>
double terminal_value(const P& pos, bool& ended) {
  const Status s = pos.status();
  ended = s != Status::ONGOING;
  if (!ended) return 0.0;
  const Color winner = s == Status::SENTE_WIN ? SENTE : GOTE;
  return winner == pos.side_to_move() ? 1.0 : -1.0;
}

template <class G>
class BatchMCTS {
 public:
  using Position = typename G::Position;
  using Move = typename G::Move;

  struct Edge {
    Move move;
    int32_t action = 0;
    int32_t child = -1;   // 子の Node の番号（まだ作っていなければ -1）
    double prior = 0.0;
    double n = 0.0;       // 訪問回数
    double w = 0.0;       // 子に進んだときの価値の合計（この局面の手番側から見て）
  };

  struct Node {
    Position pos;
    uint64_t key = 0;
    int32_t edge_begin = 0;
    int32_t edge_count = 0;
    bool expanded = false;
    bool terminal = false;
    double value = 0.0;   // 終局のときの価値
    double v_net = 0.0;   // ネットの価値
    double n_sum = 0.0;   // 子の訪問回数の合計（= この局面の訪問回数）
    double w_sum = 0.0;
    int8_t proof = 0;     // solver: 手番側から見て 1 = 勝ちで確定、-1 = 負けで確定、0 = 未確定
    int16_t dist = 0;     // solver: 確定したときの、決着までの手数
  };

  struct Tree {
    std::vector<Node> nodes;
    std::vector<Edge> edges;
    std::unordered_map<uint64_t, int> hist;   // 対局の履歴の局面キーの出現回数（root を含む）
    // 探索中の状態
    bool active = false;
    bool finished = false;                         // 読み終わった（take_finished() で知らせる）
    int target = 0;                                // root の訪問回数がこれになるまで読む
    bool noise_pending = false;
    int32_t pending = -1;                          // 評価待ちの葉
    std::vector<std::pair<int32_t, int32_t>> path; // (node, edge) の列
    std::vector<uint64_t> path_keys;               // root より下の局面キー
    std::mt19937_64 rng;
  };

  BatchMCTS(int num_trees, MCTSConfig cfg, uint64_t seed, int threads = 1)
      : cfg_(cfg), trees_(num_trees), threads_(std::max(1, threads)) {
    for (int t = 0; t < num_trees; ++t) trees_[t].rng.seed(seed + 0x9E3779B97F4A7C15ull * (t + 1));
  }

  int num_trees() const { return int(trees_.size()); }
  const MCTSConfig& config() const { return cfg_; }

  // ---- root の設定 ----
  // history: 開始局面から pos までの局面キー（pos を含む）。空なら pos だけ
  void set_root(int t, const Position& pos, const std::vector<uint64_t>& history) {
    Tree& tr = idle_tree(t);
    tr.nodes.clear();
    tr.edges.clear();
    tr.hist.clear();
    tr.nodes.push_back(make_node(pos));
    if (history.empty()) {
      tr.hist[tr.nodes[0].key] = 1;
    } else {
      for (uint64_t k : history) ++tr.hist[k];
    }
  }

  // root で行動番号 action の手を指した後の局面を、新しい root にする（読んだ部分木を使い回す）
  void advance(int t, int action) {
    Tree& tr = idle_tree(t);
    if (tr.nodes.empty()) throw std::logic_error("set_root() first");
    const Node& r = tr.nodes[0];
    int32_t child = -1;
    Move mv = action_to_move<G>(r.pos, action);
    for (int i = 0; i < r.edge_count; ++i) {
      const Edge& e = tr.edges[r.edge_begin + i];
      if (e.action == action) {
        child = e.child;
        mv = e.move;
        break;
      }
    }
    std::vector<Node> nodes;
    std::vector<Edge> edges;
    if (child < 0) {
      nodes.push_back(make_node(r.pos.after(mv)));
    } else {
      copy_subtree(tr, child, nodes, edges);
    }
    tr.nodes.swap(nodes);
    tr.edges.swap(edges);
    ++tr.hist[tr.nodes[0].key];
  }

  // ---- 探索 ----
  // trees の各木を、root の訪問回数が simulations になるまで読む対象に加える（使い回した木の訪問回数も数える）。
  // ほかの木の探索はそのまま続く。木ごとに読み終わる時期が違ってよい（読み終わった木は take_finished() で分かる）
  void begin(const std::vector<int>& trees, int simulations, bool add_noise) {
    for (int t : trees) {
      Tree& tr = idle_tree(t);
      if (tr.nodes.empty()) throw std::logic_error("set_root() first");
      tr.target = simulations;
      tr.pending = -1;
      tr.finished = false;
      if (done(tr.nodes[0], simulations)) {
        finished_.push_back(t);
        continue;
      }
      tr.noise_pending = add_noise;
      if (add_noise && tr.nodes[0].expanded) {
        apply_noise(tr);
        tr.noise_pending = false;
      }
      tr.active = true;
      active_.push_back(t);
    }
  }

  // 前回の呼び出しから読み終わった木の番号（呼ぶと空になる）
  std::vector<int> take_finished() {
    std::vector<int> out;
    out.swap(finished_);
    return out;
  }

  bool has_active() const { return !active_.empty(); }

  // 評価待ちの葉を選び、その入力を obs（leaves × obs_size）に書く。葉の数を返す
  int gather(std::vector<float>& obs) {
    // 木ごとに独立なので、スレッドに分けられる
    parallel_for(int(active_.size()), [&](int i) { select_one(tree(active_[i])); });
    collect_finished();
    pending_.clear();
    for (int t : active_) {
      if (tree(t).pending >= 0) pending_.push_back(t);
    }
    obs.resize(size_t(pending_.size()) * obs_size<G>());
    parallel_for(int(pending_.size()), [&](int i) {
      const Tree& tr = tree(pending_[i]);
      encode<G>(tr.nodes[tr.pending].pos, obs.data() + size_t(i) * obs_size<G>());
    });
    return int(pending_.size());
  }

  // gather() で返した k 番目の葉の局面（ネットの代わりに、プレイアウトで評価するときに使う）
  const Position& pending_position(int k) const {
    const Tree& tr = trees_.at(pending_.at(k));
    return tr.nodes[tr.pending].pos;
  }

  // gather() で返した葉の評価（logits: leaves × num_actions、values: leaves）を受け取り、展開して値を戻す
  void scatter(const float* logits, const float* values) {
    parallel_for(int(pending_.size()), [&](int i) {
      Tree& tr = tree(pending_[i]);
      const int32_t leaf = tr.pending;
      expand(tr, leaf, logits + size_t(i) * G::kNumActions, values[i]);
      if (leaf == 0 && tr.noise_pending) {
        apply_noise(tr);
        tr.noise_pending = false;
      }
      const Node& nd = tr.nodes[leaf];
      const double v = nd.terminal ? nd.value : (cfg_.solver && nd.proof != 0) ? double(nd.proof) : double(values[i]);
      backup(tr, v);
      tr.pending = -1;
      if (done(tr.nodes[0], tr.target)) tr.finished = true;
    });
    collect_finished();
  }

  // ---- 結果 ----
  const Node& root(int t) const { return trees_.at(t).nodes[0]; }
  const Edge* root_edges(int t) const {
    const Tree& tr = trees_.at(t);
    return tr.edges.data() + tr.nodes[0].edge_begin;
  }

  double root_q(int t) const {
    const Node& r = root(t);
    if (r.proof != 0) return double(r.proof);
    return r.n_sum > 0 ? r.w_sum / r.n_sum : r.v_net;
  }

  // root の i 番目の手の子局面（まだ作っていなければ nullptr）
  const Node* root_child(int t, int i) const {
    const Tree& tr = trees_.at(t);
    const int32_t c = tr.edges[tr.nodes[0].edge_begin + i].child;
    return c >= 0 ? &tr.nodes[c] : nullptr;
  }

  // 訪問回数の割合を num_actions 長の配列に書く（学習の方策の目標）
  void policy(int t, float* out) const {
    std::fill(out, out + G::kNumActions, 0.0f);
    const Node& r = root(t);
    if (!r.expanded || r.n_sum <= 0) return;
    const Edge* e = root_edges(t);
    for (int i = 0; i < r.edge_count; ++i) out[e[i].action] = float(e[i].n / r.n_sum);
  }

  // 訪問回数から手を選び、root の何番目の手かを返す。temperature<=0 なら最多訪問（同数なら事前確率の高い手）
  int choose(int t, double temperature) {
    Tree& tr = tree(t);
    const Node& r = tr.nodes[0];
    if (!r.expanded || r.edge_count == 0) throw std::logic_error("root is not expanded");
    const Edge* e = tr.edges.data() + r.edge_begin;
    if (cfg_.solver) {
      const int i = choose_proven(tr);
      if (i >= 0) return i;
    }
    if (temperature <= 1e-6) {
      if (cfg_.solver) {
        // 相手の勝ちが確定した手は、ほかに望みのある手（平均の値が kHopeless より上）があれば選ばない。
        // すでに負けている局面では、どの手も負けなので、ふつうに訪問回数で選ぶ（最長で粘る手は、深く読まれて
        // 先に「負けが確定」しやすいので、外すとかえって早く負ける手を選んでしまう）
        int best = -1;
        for (int i = 0; i < r.edge_count; ++i) {
          if (child_proof(tr, e[i]) == 1) continue;
          if (best < 0 || e[i].n > e[best].n || (e[i].n == e[best].n && e[i].prior > e[best].prior)) best = i;
        }
        if (best >= 0 && e[best].n > 0 && e[best].w / e[best].n > kHopeless) return best;
      }
      int best = 0;
      for (int i = 1; i < r.edge_count; ++i) {
        if (e[i].n > e[best].n || (e[i].n == e[best].n && e[i].prior > e[best].prior)) best = i;
      }
      return best;
    }
    std::vector<double> p(r.edge_count);
    for (int i = 0; i < r.edge_count; ++i) p[i] = std::pow(e[i].n, 1.0 / temperature);
    std::discrete_distribution<int> dist(p.begin(), p.end());
    return dist(tr.rng);
  }

  size_t node_count(int t) const { return trees_.at(t).nodes.size(); }

 private:
  Tree& tree(int t) {
    if (t < 0 || t >= int(trees_.size())) throw std::out_of_range("tree index");
    return trees_[t];
  }

  static constexpr double kHopeless = -0.8;  // solver: これ以下の平均の値の手は「望みがない」とみなす

  // 読み終わったか（終局・勝ちが確定した root、または目標の訪問回数）
  bool done(const Node& r, int target) const {
    return r.terminal || (cfg_.solver && r.proof == 1) || r.n_sum >= target;
  }

  // 子局面の確定した結果（子の手番側から見て。子をまだ作っていなければ 0）
  int child_proof(const Tree& tr, const Edge& e) const {
    return e.child >= 0 ? tr.nodes[e.child].proof : 0;
  }

  // root の勝ちが確定していれば、最短で勝つ手を返す（同じ手数なら多く読んだ手）。確定していなければ -1。
  // 負けが確定したときは -1 を返し、ふつうに訪問回数で選ぶ（上の説明）
  int choose_proven(const Tree& tr) const {
    const Node& r = tr.nodes[0];
    if (r.proof != 1) return -1;
    const Edge* e = tr.edges.data() + r.edge_begin;
    int best = -1;
    for (int i = 0; i < r.edge_count; ++i) {
      if (e[i].child < 0) continue;
      const Node& c = tr.nodes[e[i].child];
      if (c.proof != -1) continue;
      if (best < 0 || c.dist < tr.nodes[e[best].child].dist ||
          (c.dist == tr.nodes[e[best].child].dist && e[i].n > e[best].n))
        best = i;
    }
    return best;
  }

  // 子の確定した結果から、node の結果を決め直す（solver）
  void update_proof(Tree& tr, int32_t node) {
    Node& nd = tr.nodes[node];
    if (nd.terminal || !nd.expanded || nd.edge_count == 0) return;
    bool all_lost = true;  // すべての子が「子の手番側の勝ち」で確定
    int win = -1, lose = -1;
    for (int i = 0; i < nd.edge_count; ++i) {
      const Edge& e = tr.edges[nd.edge_begin + i];
      if (e.child < 0) {
        all_lost = false;
        continue;
      }
      const Node& c = tr.nodes[e.child];
      if (c.proof == -1) {
        win = win < 0 ? c.dist + 1 : std::min(win, c.dist + 1);
      } else if (c.proof == 1) {
        lose = std::max(lose, c.dist + 1);
      } else {
        all_lost = false;
      }
    }
    if (win >= 0) {
      nd.proof = 1;
      nd.dist = int16_t(win);
    } else if (all_lost) {
      nd.proof = -1;
      nd.dist = int16_t(lose);
    }
  }

  // 読んでいる途中の木は変えられない（読み終わるのを待つ）
  Tree& idle_tree(int t) {
    Tree& tr = tree(t);
    if (tr.active) throw std::logic_error("the tree is being searched; wait until it finishes");
    return tr;
  }

  Node make_node(const Position& pos) const {
    Node nd;
    nd.pos = pos;
    nd.key = pos.key();
    bool ended = false;
    nd.value = terminal_value(pos, ended);
    nd.terminal = ended;
    return nd;
  }

  // finished の印が付いた木を、読む対象から外して finished_ に移す（スレッドの外で、決まった順に）
  void collect_finished() {
    size_t k = 0;
    for (int t : active_) {
      Tree& tr = trees_[t];
      if (tr.finished && tr.pending < 0) {
        tr.active = false;
        tr.finished = false;
        finished_.push_back(t);
      } else {
        active_[k++] = t;
      }
    }
    active_.resize(k);
  }

  template <class F>
  void parallel_for(int n, F&& f) {
    const int k = std::min(threads_, n / 64);  // 少ないときはスレッドを起こすほうが高くつく
    if (k <= 1) {
      for (int i = 0; i < n; ++i) f(i);
      return;
    }
    std::vector<std::thread> ths;
    ths.reserve(k);
    for (int w = 0; w < k; ++w) {
      ths.emplace_back([&, w] {
        for (int i = w; i < n; i += k) f(i);
      });
    }
    for (auto& th : ths) th.join();
  }

  int select_child(const Tree& tr, const Node& nd) const {
    const Edge* e = tr.edges.data() + nd.edge_begin;
    const double total = nd.n_sum;
    const double fpu = (total > 0 ? nd.w_sum / total : nd.v_net) - cfg_.fpu_reduction;
    const double sq = std::sqrt(total + 1.0);
    int best = 0;
    double best_score = -1e300;
    for (int i = 0; i < nd.edge_count; ++i) {
      double q = e[i].n > 0 ? e[i].w / e[i].n : fpu;
      if (cfg_.solver && e[i].child >= 0 && tr.nodes[e[i].child].proof != 0) q = -double(tr.nodes[e[i].child].proof);
      const double u = cfg_.c_puct * e[i].prior * (sq / (1.0 + e[i].n));
      const double s = q + u;
      if (s > best_score) {  // 同点なら先の手（numpy の argmax と同じ）
        best_score = s;
        best = i;
      }
    }
    return best;
  }

  int32_t child_of(Tree& tr, int32_t node, int i) {
    const int32_t ei = tr.nodes[node].edge_begin + i;
    if (tr.edges[ei].child >= 0) return tr.edges[ei].child;
    Node c = make_node(tr.nodes[node].pos.after(tr.edges[ei].move));
    if (c.terminal) {
      c.proof = c.value > 0 ? 1 : -1;
      c.dist = 0;
    }
    if (!c.terminal && cfg_.repetition_limit > 0) {
      auto it = tr.hist.find(c.key);
      int count = it == tr.hist.end() ? 0 : it->second;
      count += int(std::count(tr.path_keys.begin(), tr.path_keys.end(), c.key));
      if (count + 1 >= cfg_.repetition_limit) {
        // この局面を作った側（親の手番）の負け = 子の手番側の勝ち
        c.terminal = true;
        c.value = 1.0;
        c.proof = 1;
        c.dist = 0;
      }
    }
    tr.nodes.push_back(c);
    const int32_t idx = int32_t(tr.nodes.size() - 1);
    tr.edges[ei].child = idx;
    return idx;
  }

  // 評価の要る葉が見つかるか、読み終わるまで下る（終局の葉はその場で値を戻して、もう一度下る）
  void select_one(Tree& tr) {
    while (true) {
      if (done(tr.nodes[0], tr.target)) {
        tr.finished = true;
        return;
      }
      tr.path.clear();
      tr.path_keys.clear();
      int32_t node = 0;
      // 確定した局面より下は読まない（root は、負けが確定しても読み続けるので除く）
      while (tr.nodes[node].expanded && !tr.nodes[node].terminal &&
             !(cfg_.solver && node != 0 && tr.nodes[node].proof != 0)) {
        const int i = select_child(tr, tr.nodes[node]);
        tr.path.emplace_back(node, i);
        node = child_of(tr, node, i);
        tr.path_keys.push_back(tr.nodes[node].key);
      }
      if (tr.nodes[node].terminal) {
        backup(tr, tr.nodes[node].value);
        continue;
      }
      if (cfg_.solver && node != 0 && tr.nodes[node].proof != 0) {  // 確定した局面は、その値を戻す
        backup(tr, double(tr.nodes[node].proof));
        continue;
      }
      tr.pending = node;
      return;
    }
  }

  void expand(Tree& tr, int32_t node, const float* logits, float value) {
    typename G::MoveList ml = tr.nodes[node].pos.legal_moves();
    Node& nd = tr.nodes[node];
    nd.expanded = true;
    nd.v_net = double(value);
    const int k = ml.size();
    if (k == 0) {  // 指す手がない（通常は status で終局になっている）
      nd.terminal = true;
      nd.value = -1.0;
      nd.proof = -1;
      nd.dist = 0;
      return;
    }
    nd.edge_begin = int32_t(tr.edges.size());
    nd.edge_count = k;
    double mx = -1e300;
    for (int i = 0; i < k; ++i) {
      Edge e;
      e.move = ml[i];
      e.action = move_to_action<G>(nd.pos, ml[i]);
      mx = std::max(mx, double(logits[e.action]));
      tr.edges.push_back(e);
    }
    double sum = 0.0;
    for (int i = 0; i < k; ++i) {
      Edge& e = tr.edges[nd.edge_begin + i];
      e.prior = std::exp(double(logits[e.action]) - mx);
      sum += e.prior;
    }
    for (int i = 0; i < k; ++i) tr.edges[nd.edge_begin + i].prior /= sum;
    if (cfg_.solver) {
      // すべての子局面を作って終局かどうかを調べ、この局面の結果が確定するかを見る
      for (int i = 0; i < k; ++i) child_of(tr, node, i);
      update_proof(tr, node);
    }
  }

  void apply_noise(Tree& tr) {
    Node& r = tr.nodes[0];
    if (!r.expanded || r.edge_count < 2) return;
    std::gamma_distribution<double> gamma(cfg_.dirichlet_alpha, 1.0);
    std::vector<double> g(r.edge_count);
    double sum = 0.0;
    for (double& x : g) sum += (x = gamma(tr.rng));
    const double f = cfg_.noise_fraction;
    for (int i = 0; i < r.edge_count; ++i) {
      Edge& e = tr.edges[r.edge_begin + i];
      e.prior = (1 - f) * e.prior + f * (sum > 0 ? g[i] / sum : 1.0 / r.edge_count);
    }
  }

  // value: 葉の手番側から見た価値。手番が替わるたびに符号を反転させながら root まで戻す
  void backup(Tree& tr, double value) {
    double v = value;
    for (auto it = tr.path.rbegin(); it != tr.path.rend(); ++it) {
      v = -v;
      Node& nd = tr.nodes[it->first];
      Edge& e = tr.edges[nd.edge_begin + it->second];
      e.n += 1.0;
      e.w += v;
      nd.n_sum += 1.0;
      nd.w_sum += v;
      if (cfg_.solver) update_proof(tr, it->first);
    }
    tr.path.clear();
  }

  // src の node 以下を、番号を付け直して nodes・edges にコピーする（node が新しい root = 0 番になる）
  static void copy_subtree(const Tree& src, int32_t node, std::vector<Node>& nodes, std::vector<Edge>& edges) {
    std::vector<std::pair<int32_t, int32_t>> stack;  // (元の番号, 新しい番号)
    nodes.push_back(src.nodes[node]);
    stack.emplace_back(node, 0);
    while (!stack.empty()) {
      auto [old_i, new_i] = stack.back();
      stack.pop_back();
      const Node& on = src.nodes[old_i];
      if (!on.expanded || on.edge_count == 0) continue;
      const int32_t eb = int32_t(edges.size());
      nodes[new_i].edge_begin = eb;
      for (int i = 0; i < on.edge_count; ++i) edges.push_back(src.edges[on.edge_begin + i]);
      for (int i = 0; i < on.edge_count; ++i) {
        const int32_t oc = src.edges[on.edge_begin + i].child;
        if (oc < 0) continue;
        nodes.push_back(src.nodes[oc]);
        const int32_t nc = int32_t(nodes.size() - 1);
        edges[eb + i].child = nc;
        stack.emplace_back(oc, nc);
      }
    }
  }

  MCTSConfig cfg_;
  std::vector<Tree> trees_;
  int threads_;
  std::vector<int> active_;    // 読んでいる途中の木
  std::vector<int> pending_;   // gather() で葉を返した木（scatter() を待っている）
  std::vector<int> finished_;  // 読み終わって、まだ知らせていない木
};

}  // namespace rl
