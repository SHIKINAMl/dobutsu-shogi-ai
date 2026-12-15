// C++ の MCTS（core/include/rl/mcts.hpp）を Python に公開する。動物将棋・京都将棋で共通
#pragma once

#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <vector>

#include "rl/az_player.hpp"
#include "rl/mcts.hpp"
#include "rl/net.hpp"
#include "rl/pure_mcts.hpp"

namespace rl_bind {

namespace py = pybind11;

template <class G>
void bind_rl(py::module_ m) {
  using M = rl::BatchMCTS<G>;
  using Position = typename G::Position;
  constexpr int P = rl::planes<G>(), R = G::kRows, C = G::kCols, A = G::kNumActions;

  m.def("encode_planes", [](const Position& pos) {
        py::array_t<float> out({P, R, C});
        rl::encode<G>(pos, out.mutable_data());
        return out;
      }, py::arg("position"), "局面を (planes, rows, cols) の float32 配列にする（手番側から見た向き）");

  py::class_<M>(m, "MCTS", "AlphaZero型の MCTS。たくさんの探索木をまとめて進め、葉の評価は Python に任せる")
      .def(py::init([](int num_trees, double c_puct, double fpu_reduction, double dirichlet_alpha,
                       double noise_fraction, int repetition_limit, uint64_t seed, int threads, bool solver) {
             rl::MCTSConfig cfg;
             cfg.c_puct = c_puct;
             cfg.fpu_reduction = fpu_reduction;
             cfg.dirichlet_alpha = dirichlet_alpha;
             cfg.noise_fraction = noise_fraction;
             cfg.repetition_limit = repetition_limit;
             cfg.solver = solver;
             return new M(num_trees, cfg, seed, threads);
           }),
           py::arg("num_trees"), py::arg("c_puct") = 1.5, py::arg("fpu_reduction") = 0.2,
           py::arg("dirichlet_alpha") = 0.6, py::arg("noise_fraction") = 0.25, py::arg("repetition_limit") = 3,
           py::arg("seed") = 0, py::arg("threads") = 1, py::arg("solver") = false)
      .def_property_readonly("num_trees", &M::num_trees)
      .def("set_root", &M::set_root, py::arg("tree"), py::arg("position"),
           py::arg("history") = std::vector<uint64_t>{}, "root を設定する。history は root までの局面キー（root を含む）")
      .def("advance", &M::advance, py::arg("tree"), py::arg("action"),
           "root で action の手を指した後の局面を新しい root にする（部分木を使い回す）")
      .def("begin", &M::begin, py::arg("trees"), py::arg("simulations"), py::arg("add_noise") = false,
           "trees を読む対象に加える（ほかの木の探索は続く）")
      .def("take_finished", &M::take_finished, "前回から読み終わった木の番号（呼ぶと空になる）")
      .def_property_readonly("has_active", &M::has_active, "読んでいる途中の木があるか")
      .def("gather", [](M& self) {
            std::vector<float> buf;
            int n;
            {
              py::gil_scoped_release release;
              n = self.gather(buf);
            }
            py::array_t<float> out({n, P, R, C});
            std::copy(buf.begin(), buf.end(), out.mutable_data());
            return out;
          }, "評価待ちの葉の入力 (leaves, planes, rows, cols)。読んでいる木がなければ 0 件")
      .def("scatter", [](M& self, py::array_t<float, py::array::c_style | py::array::forcecast> logits,
                         py::array_t<float, py::array::c_style | py::array::forcecast> values) {
            if (logits.ndim() != 2 || logits.shape(1) != A || values.ndim() != 1 ||
                values.shape(0) != logits.shape(0)) {
              throw std::invalid_argument("scatter: logits must be (leaves, num_actions), values (leaves,)");
            }
            const float* lp = logits.data();
            const float* vp = values.data();
            py::gil_scoped_release release;
            self.scatter(lp, vp);
          }, py::arg("logits"), py::arg("values"))
      .def("root_obs", [](const M& self, const std::vector<int>& trees) {
            py::array_t<float> out({int(trees.size()), P, R, C});
            float* p = out.mutable_data();
            for (size_t i = 0; i < trees.size(); ++i) rl::encode<G>(self.root(trees[i]).pos, p + i * P * R * C);
            return out;
          }, py::arg("trees"))
      .def("policies", [](const M& self, const std::vector<int>& trees) {
            py::array_t<float> out({int(trees.size()), A});
            float* p = out.mutable_data();
            for (size_t i = 0; i < trees.size(); ++i) self.policy(trees[i], p + i * A);
            return out;
          }, py::arg("trees"), "root の訪問回数の割合 (len(trees), num_actions)")
      .def("choose", [](M& self, const std::vector<int>& trees, const std::vector<double>& temperatures) {
            if (temperatures.size() != trees.size()) throw std::invalid_argument("choose: lengths differ");
            std::vector<int> actions(trees.size());
            for (size_t i = 0; i < trees.size(); ++i) {
              actions[i] = self.root_edges(trees[i])[self.choose(trees[i], temperatures[i])].action;
            }
            return actions;
          }, py::arg("trees"), py::arg("temperatures"),
          "訪問回数から手を選び、行動番号を返す（温度 0 なら最多訪問）")
      .def("root_moves", [](const M& self, int t) {
            std::vector<typename G::Move> out;
            const auto* e = self.root_edges(t);
            for (int i = 0; i < self.root(t).edge_count; ++i) out.push_back(e[i].move);
            return out;
          }, py::arg("tree"))
      .def("root_actions", [](const M& self, int t) {
            std::vector<int> out;
            const auto* e = self.root_edges(t);
            for (int i = 0; i < self.root(t).edge_count; ++i) out.push_back(e[i].action);
            return out;
          }, py::arg("tree"))
      .def("root_visits", [](const M& self, int t) {
            std::vector<double> out;
            const auto* e = self.root_edges(t);
            for (int i = 0; i < self.root(t).edge_count; ++i) out.push_back(e[i].n);
            return out;
          }, py::arg("tree"))
      .def("root_priors", [](const M& self, int t) {
            std::vector<double> out;
            const auto* e = self.root_edges(t);
            for (int i = 0; i < self.root(t).edge_count; ++i) out.push_back(e[i].prior);
            return out;
          }, py::arg("tree"))
      .def("root_q", &M::root_q, py::arg("tree"), "root の平均価値（手番側から見て）")
      .def("root_position", [](const M& self, int t) { return self.root(t).pos; }, py::arg("tree"))
      .def("is_terminal", [](const M& self, int t) { return self.root(t).terminal; }, py::arg("tree"))
      .def("root_proof", [](const M& self, int t) { return std::make_pair(int(self.root(t).proof), int(self.root(t).dist)); },
           py::arg("tree"), "solver: root の確定した結果（手番側から見て 1 勝ち・-1 負け・0 未確定）と、決着までの手数")
      .def("node_count", &M::node_count, py::arg("tree"));

  m.def("az_search", [](const rl::PolicyValueNet& net, const Position& pos, const std::vector<uint64_t>& history,
                        int simulations, uint64_t seed, double time_limit, bool solver) {
        rl::AZMove<G> r;
        {
          py::gil_scoped_release release;
          r = rl::az_search<G>(net, pos, history, simulations, seed, time_limit, solver);
        }
        py::dict d;
        d["move"] = r.move;
        d["q"] = r.q;
        d["visits"] = r.visits;
        d["visit_share"] = r.visit_share;
        d["pv"] = r.pv;
        d["proof"] = r.proof;
        d["dist"] = r.dist;
        return d;
      }, py::arg("net"), py::arg("position"), py::arg("history") = std::vector<uint64_t>{},
      py::arg("simulations") = 200, py::arg("seed") = 0, py::arg("time_limit") = 0.0, py::arg("solver") = true,
      "学習したネット（C++ の推論）と MCTS で1手を選ぶ。time_limit（秒）が正なら時間で打ち切る。"
      "solver なら勝ち負けが確定した局面を確定した値で扱う（MCTS-Solver）。{move, q, visits, visit_share, pv, proof, dist}");

  m.def("pure_mcts_search", [](const Position& pos, const std::vector<uint64_t>& history, int simulations,
                               uint64_t seed, double time_limit, bool solver, int playouts) {
        rl::AZMove<G> r;
        {
          py::gil_scoped_release release;
          r = rl::pure_mcts_search<G>(pos, history, simulations, seed, time_limit, solver, playouts);
        }
        py::dict d;
        d["move"] = r.move;
        d["q"] = r.q;
        d["visits"] = r.visits;
        d["pv"] = r.pv;
        d["proof"] = r.proof;
        d["dist"] = r.dist;
        return d;
      }, py::arg("position"), py::arg("history") = std::vector<uint64_t>{}, py::arg("simulations") = 1000,
      py::arg("seed") = 0, py::arg("time_limit") = 0.0, py::arg("solver") = true, py::arg("playouts") = 4,
      "純粋な MCTS（ネットなし。でたらめな対局で葉を評価する）で1手を選ぶ。{move, q, visits, pv, proof, dist}");
}

// 学習したネットの推論（C++）。ゲームによらないので、1回だけ公開する
inline void bind_aznet(py::module_ m) {
  using N = rl::PolicyValueNet;
  py::class_<N>(m, "AZNet", "学習したネット（dobutsu.rl.export で書き出した重み）の、C++ による推論")
      .def(py::init([](py::bytes data) {
             const std::string s = data;
             return new N(N::from_bytes(s.data(), s.size()));
           }), py::arg("data"), "重みファイルの中身（bytes）から作る")
      .def_property_readonly("game", [](const N& n) { return n.shape().game == 0 ? "dobutsu" : "kyoto"; })
      .def_property_readonly("num_actions", [](const N& n) { return n.shape().num_actions; })
      .def("forward", [](const N& n, py::array_t<float, py::array::c_style | py::array::forcecast> obs) {
            const rl::NetShape& s = n.shape();
            if (obs.ndim() != 4 || obs.shape(1) != s.planes || obs.shape(2) != s.rows || obs.shape(3) != s.cols)
              throw std::invalid_argument("forward: obs must be (n, planes, rows, cols)");
            const int k = int(obs.shape(0));
            py::array_t<float> logits({k, s.num_actions});
            py::array_t<float> values(k);
            const float* in = obs.data();
            float* lp = logits.mutable_data();
            float* vp = values.mutable_data();
            {
              py::gil_scoped_release release;
              n.forward_batch(in, k, lp, vp);
            }
            return py::make_tuple(logits, values);
          }, py::arg("obs"), "(logits (n, num_actions), values (n,)) を返す");
}

}  // namespace rl_bind
