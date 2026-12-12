// C++コアを Python モジュール dobutsu._core として公開する
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <functional>
#include <vector>

#include "dobutsu/eval.hpp"
#include "dobutsu/game.hpp"
#include "dobutsu/position.hpp"
#include "dobutsu/search.hpp"
#include "dobutsu/solver.hpp"
#include "kyoto/eval.hpp"
#include "kyoto/game.hpp"
#include "kyoto/position.hpp"
#include "kyoto/search.hpp"
#include "rl_bindings.hpp"

namespace py = pybind11;
using namespace dobutsu;

namespace {

std::vector<Move> to_vector(const MoveList& ml) { return std::vector<Move>(ml.begin(), ml.end()); }

// ---- 京都将棋（dobutsu._core.kyoto）。手番・勝敗の型は動物将棋と共通 ----
void bind_kyoto(py::module_ k) {
  namespace ky = kyoto;
  k.attr("NUM_ACTIONS") = ky::kNumActions;
  k.attr("NUM_SQUARES") = ky::kSquares;
  k.attr("ROWS") = ky::kRows;
  k.attr("COLS") = ky::kCols;
  k.attr("MATE") = ky::kMate;
  k.attr("MATE_BOUND") = ky::kMateBound;

  py::enum_<ky::Face>(k, "Face")
      .value("PAWN", ky::PAWN).value("ROOK", ky::ROOK)
      .value("TOKIN", ky::TOKIN).value("LANCE", ky::LANCE)
      .value("SILVER", ky::SILVER).value("BISHOP", ky::BISHOP)
      .value("GOLD", ky::GOLD).value("KNIGHT", ky::KNIGHT)
      .value("KING", ky::KING);
  py::enum_<ky::EndReason>(k, "EndReason")
      .value("NONE", ky::EndReason::NONE)
      .value("CHECKMATE", ky::EndReason::CHECKMATE)
      .value("REPETITION", ky::EndReason::REPETITION);

  k.def("square_name", &ky::square_name, py::arg("sq"));
  k.def("parse_square", [](const std::string& s) { return ky::parse_square(s); }, py::arg("name"));
  k.def("face_letter", [](ky::Face f) { return std::string(1, ky::face_letter(f)); }, py::arg("face"));

  py::class_<ky::Move>(k, "Move")
      .def_static("parse", [](const std::string& s) { return ky::Move::parse(s); }, py::arg("text"))
      .def_static("from_id", &ky::Move::from_id, py::arg("id"))
      .def_property_readonly("id", &ky::Move::id)
      .def_property_readonly("from_square", &ky::Move::from)
      .def_property_readonly("to_square", &ky::Move::to)
      .def_property_readonly("is_drop", &ky::Move::is_drop)
      .def_property_readonly("drop_face", [](const ky::Move& mv) -> py::object {
        return mv.is_drop() ? py::cast(mv.drop_face()) : py::none();
      })
      .def("__str__", &ky::Move::to_string)
      .def("__repr__", [](const ky::Move& mv) { return "Move('" + mv.to_string() + "')"; })
      .def("__eq__", [](const ky::Move& a, const ky::Move& b) { return a == b; })
      .def("__hash__", [](const ky::Move& mv) { return mv.id(); });

  py::class_<ky::Position>(k, "Position")
      .def(py::init([]() { return ky::Position::initial(); }))
      .def_static("initial", &ky::Position::initial)
      .def_static("from_string", [](const std::string& s) { return ky::Position::from_string(s); }, py::arg("text"))
      .def("__str__", &ky::Position::to_string)
      .def("__repr__", [](const ky::Position& p) { return "kyoto.Position('" + p.to_string() + "')"; })
      .def("__eq__", [](const ky::Position& a, const ky::Position& b) { return a == b; })
      .def("__hash__", [](const ky::Position& p) { return std::hash<uint64_t>{}(p.key()); })
      .def_property_readonly("side_to_move", &ky::Position::side_to_move)
      .def_property_readonly("status", &ky::Position::status)
      .def_property_readonly("is_terminal", &ky::Position::is_terminal)
      .def_property_readonly("in_check", &ky::Position::in_check)
      .def("cell", [](const ky::Position& p, int sq) -> py::object {
            const ky::Cell x = p.cell(sq);
            if (x == ky::kEmpty) return py::none();
            return py::make_tuple(ky::cell_color(x), ky::cell_face(x));
          }, py::arg("sq"), "マスの駒 (手番, 面)。空なら None")
      .def("hand", &ky::Position::hand, py::arg("color"), py::arg("kind"), "持ち駒の枚数。kind: 0=歩飛 1=と香 2=銀角 3=金桂")
      .def("king_square", &ky::Position::king_square, py::arg("color"))
      .def("attacked_by", &ky::Position::attacked_by, py::arg("color"))
      .def("legal_moves", [](const ky::Position& p) {
        const ky::MoveList ml = p.legal_moves();
        return std::vector<ky::Move>(ml.begin(), ml.end());
      })
      .def("is_legal", &ky::Position::is_legal, py::arg("move"))
      .def("after", &ky::Position::after, py::arg("move"))
      .def("after", [](const ky::Position& p, const std::string& s) {
            const ky::Move mv = ky::Move::parse(s);
            if (!p.is_legal(mv)) throw std::invalid_argument("illegal move: " + s);
            return p.after(mv);
          }, py::arg("move"))
      .def("key", &ky::Position::key)
      .def("rotated", &ky::Position::rotated);

  py::class_<ky::Game>(k, "Game")
      .def(py::init<ky::Position, int>(), py::arg("start") = ky::Position::initial(), py::arg("repetition_limit") = 3)
      .def_property_readonly("position", &ky::Game::position)
      .def_property_readonly("start_position", &ky::Game::start_position)
      .def_property_readonly("positions", &ky::Game::positions)
      .def_property_readonly("moves", &ky::Game::moves)
      .def_property_readonly("keys", &ky::Game::keys)
      .def_property_readonly("ply", &ky::Game::ply)
      .def_property_readonly("result", &ky::Game::result)
      .def_property_readonly("end_reason", &ky::Game::end_reason)
      .def_property_readonly("is_over", &ky::Game::is_over)
      .def_property_readonly("repetition_limit", &ky::Game::repetition_limit)
      .def("play", &ky::Game::play, py::arg("move"))
      .def("play", [](ky::Game& g, const std::string& s) { g.play(ky::Move::parse(s)); }, py::arg("move"))
      .def("undo", &ky::Game::undo)
      .def("repetition_count", [](const ky::Game& g, const ky::Position& p) { return g.repetition_count(p.key()); },
           py::arg("position"))
      .def("would_lose_by_repetition", &ky::Game::would_lose_by_repetition, py::arg("move"));

  k.def("perft", &ky::perft, py::arg("position"), py::arg("depth"), py::call_guard<py::gil_scoped_release>());
  k.def("evaluate", [](const ky::Position& p) {
        if (p.is_terminal()) throw std::invalid_argument("evaluate() needs an ongoing position");
        return ky::evaluate(p);
      }, py::arg("position"));
  k.def("face_value", &ky::face_value, py::arg("face"));
  k.def("hand_value", &ky::hand_value, py::arg("kind"));

  py::class_<ky::SearchOptions>(k, "SearchOptions")
      .def(py::init([](int max_depth, double time_limit, uint64_t node_limit, bool alphabeta, bool use_tt,
                       bool use_ordering, bool use_quiescence, int repetition_limit) {
             ky::SearchOptions o;
             o.max_depth = max_depth;
             o.time_limit = time_limit;
             o.node_limit = node_limit;
             o.alphabeta = alphabeta;
             o.use_tt = use_tt;
             o.use_ordering = use_ordering;
             o.use_quiescence = use_quiescence;
             o.repetition_limit = repetition_limit;
             return o;
           }),
           py::arg("max_depth") = 64, py::arg("time_limit") = 0.0, py::arg("node_limit") = 0,
           py::arg("alphabeta") = true, py::arg("use_tt") = true, py::arg("use_ordering") = true,
           py::arg("use_quiescence") = true, py::arg("repetition_limit") = 3)
      .def_readwrite("max_depth", &ky::SearchOptions::max_depth)
      .def_readwrite("time_limit", &ky::SearchOptions::time_limit)
      .def_readwrite("node_limit", &ky::SearchOptions::node_limit)
      .def_readwrite("alphabeta", &ky::SearchOptions::alphabeta);

  py::class_<ky::SearchResult>(k, "SearchResult")
      .def_property_readonly("best_move", [](const ky::SearchResult& r) -> py::object {
        return r.best_move.is_valid() ? py::cast(r.best_move) : py::none();
      })
      .def_readonly("score", &ky::SearchResult::score)
      .def_readonly("depth", &ky::SearchResult::depth)
      .def_readonly("nodes", &ky::SearchResult::nodes)
      .def_readonly("seconds", &ky::SearchResult::seconds)
      .def_readonly("pv", &ky::SearchResult::pv)
      .def_readonly("stopped", &ky::SearchResult::stopped);

  py::class_<ky::RootMoveScore>(k, "RootMoveScore")
      .def_readonly("move", &ky::RootMoveScore::move)
      .def_readonly("score", &ky::RootMoveScore::score);

  py::class_<ky::Searcher>(k, "Searcher")
      .def(py::init<int>(), py::arg("tt_size_log2") = 20)
      .def("search_game", [](ky::Searcher& s, const ky::Game& g, ky::SearchOptions opt) {
            opt.repetition_limit = g.repetition_limit();
            py::gil_scoped_release release;
            return s.search(g.position(), g.keys(), opt);
          }, py::arg("game"), py::arg("options") = ky::SearchOptions{})
      .def("analyze_game", [](ky::Searcher& s, const ky::Game& g, int depth, ky::SearchOptions opt) {
            opt.repetition_limit = g.repetition_limit();
            py::gil_scoped_release release;
            return s.analyze(g.position(), g.keys(), depth, opt);
          }, py::arg("game"), py::arg("depth") = 4, py::arg("options") = ky::SearchOptions{})
      .def("clear", &ky::Searcher::clear);
}

}  // namespace

PYBIND11_MODULE(_core, m) {
  m.doc() = "Dobutsu Shogi core engine (C++)";
  m.attr("NUM_ACTIONS") = kNumActions;
  m.attr("NUM_SQUARES") = kSquares;

  py::enum_<Color>(m, "Color").value("SENTE", SENTE).value("GOTE", GOTE);
  py::enum_<PieceType>(m, "PieceType")
      .value("CHICK", CHICK)
      .value("GIRAFFE", GIRAFFE)
      .value("ELEPHANT", ELEPHANT)
      .value("LION", LION)
      .value("HEN", HEN);
  py::enum_<Status>(m, "Status")
      .value("ONGOING", Status::ONGOING)
      .value("SENTE_WIN", Status::SENTE_WIN)
      .value("GOTE_WIN", Status::GOTE_WIN);
  py::enum_<EndReason>(m, "EndReason")
      .value("NONE", EndReason::NONE)
      .value("CATCH", EndReason::CATCH)
      .value("TRY", EndReason::TRY)
      .value("REPETITION", EndReason::REPETITION);

  m.def("square_name", &square_name, py::arg("sq"));
  m.def("parse_square", [](const std::string& s) { return parse_square(s); }, py::arg("name"));

  py::class_<Move>(m, "Move")
      .def_static("parse", [](const std::string& s) { return Move::parse(s); }, py::arg("text"))
      .def_static("from_id", &Move::from_id, py::arg("id"))
      .def_property_readonly("id", &Move::id)
      .def_property_readonly("from_square", &Move::from)
      .def_property_readonly("to_square", &Move::to)
      .def_property_readonly("is_drop", &Move::is_drop)
      .def_property_readonly("drop_type",
                             [](const Move& mv) -> py::object {
                               return mv.is_drop() ? py::cast(mv.drop_type()) : py::none();
                             })
      .def("__str__", &Move::to_string)
      .def("__repr__", [](const Move& mv) { return "Move('" + mv.to_string() + "')"; })
      .def("__eq__", [](const Move& a, const Move& b) { return a == b; })
      .def("__hash__", [](const Move& mv) { return mv.id(); });

  py::class_<Position>(m, "Position")
      .def(py::init([]() { return Position::initial(); }))
      .def_static("initial", &Position::initial)
      .def_static("from_string", [](const std::string& s) { return Position::from_string(s); },
                  py::arg("text"))
      .def("__str__", &Position::to_string)
      .def("__repr__", [](const Position& p) { return "Position('" + p.to_string() + "')"; })
      .def("__eq__", [](const Position& a, const Position& b) { return a == b; })
      .def("__hash__", [](const Position& p) { return std::hash<uint64_t>{}(p.key()); })
      .def_property_readonly("side_to_move", &Position::side_to_move)
      .def_property_readonly("status", &Position::status)
      .def_property_readonly("is_terminal", &Position::is_terminal)
      .def("cell", [](const Position& p, int sq) -> py::object {
            Cell x = p.cell(sq);
            if (x == kEmpty) return py::none();
            return py::make_tuple(cell_color(x), cell_type(x));
          }, py::arg("sq"), "マスの駒 (手番, 駒の種類)。空なら None")
      .def("hand", &Position::hand, py::arg("color"), py::arg("piece"))
      .def("lion_square", &Position::lion_square, py::arg("color"))
      .def("attacked_by", &Position::attacked_by, py::arg("color"))
      .def("legal_moves", [](const Position& p) { return to_vector(p.legal_moves()); })
      .def("is_legal", &Position::is_legal, py::arg("move"))
      .def("after", &Position::after, py::arg("move"))
      .def("after", [](const Position& p, const std::string& s) {
            Move mv = Move::parse(s);
            if (!p.is_legal(mv)) throw std::invalid_argument("illegal move: " + s);
            return p.after(mv);
          }, py::arg("move"))
      .def("key", &Position::key)
      .def("canonical_key", &Position::canonical_key)
      .def_static("from_key", &Position::from_key, py::arg("key"), "key()（または canonical_key()）から局面を作る")
      .def("rotated", &Position::rotated)
      .def("mirrored", &Position::mirrored);

  py::class_<Game>(m, "Game")
      .def(py::init<Position, int>(), py::arg("start") = Position::initial(),
           py::arg("repetition_limit") = 3)
      .def_property_readonly("position", &Game::position)
      .def_property_readonly("start_position", &Game::start_position)
      .def_property_readonly("moves", &Game::moves)
      .def_property_readonly("keys", &Game::keys)
      .def_property_readonly("positions", [](const Game& g) {
        // 開始局面から今の局面まで（棋譜の再生用）
        std::vector<Position> out{g.start_position()};
        for (Move mv : g.moves()) out.push_back(out.back().after(mv));
        return out;
      })
      .def_property_readonly("ply", &Game::ply)
      .def_property_readonly("result", &Game::result)
      .def_property_readonly("end_reason", &Game::end_reason)
      .def_property_readonly("is_over", &Game::is_over)
      .def_property_readonly("repetition_limit", &Game::repetition_limit)
      .def("play", &Game::play, py::arg("move"))
      .def("play", [](Game& g, const std::string& s) { g.play(Move::parse(s)); }, py::arg("move"))
      .def("undo", &Game::undo)
      .def("repetition_count", [](const Game& g, const Position& p) { return g.repetition_count(p.key()); },
           py::arg("position"))
      .def("would_lose_by_repetition", &Game::would_lose_by_repetition, py::arg("move"));

  m.def("perft", &perft, py::arg("position"), py::arg("depth"),
        py::call_guard<py::gil_scoped_release>());

  // ---- 評価関数・探索 ----
  m.attr("MATE") = kMate;
  m.attr("MATE_BOUND") = kMateBound;
  m.attr("KNOWN_WIN") = kKnownWin;

  py::class_<EvalWeights>(m, "EvalWeights")
      .def(py::init([](int lion_advance, int control, int hanging_ratio) {
             return EvalWeights{lion_advance, control, hanging_ratio};
           }),
           py::arg("lion_advance") = 8, py::arg("control") = 4, py::arg("hanging_ratio") = 2)
      .def_readwrite("lion_advance", &EvalWeights::lion_advance)
      .def_readwrite("control", &EvalWeights::control)
      .def_readwrite("hanging_ratio", &EvalWeights::hanging_ratio);

  m.def("table_move_order", &table_move_order, py::arg("position"),
        "合法手を1手読みで良さそうな順に並べたもの（圧縮版の表が最善手を順位で持つときの並び）");
  m.def("evaluate", [](const Position& p, const EvalWeights& w) {
        if (p.is_terminal()) throw std::invalid_argument("evaluate() needs an ongoing position");
        return evaluate(p, w);
      }, py::arg("position"), py::arg("weights") = EvalWeights{});
  m.def("piece_value", &piece_value, py::arg("piece"));
  m.def("hand_value", &hand_value, py::arg("piece"));

  py::class_<SearchOptions>(m, "SearchOptions")
      .def(py::init([](int max_depth, double time_limit, uint64_t node_limit, bool alphabeta, bool use_tt,
                       bool use_ordering, bool use_quiescence, int repetition_limit, const EvalWeights& weights) {
             SearchOptions o;
             o.max_depth = max_depth;
             o.time_limit = time_limit;
             o.node_limit = node_limit;
             o.alphabeta = alphabeta;
             o.use_tt = use_tt;
             o.use_ordering = use_ordering;
             o.use_quiescence = use_quiescence;
             o.repetition_limit = repetition_limit;
             o.weights = weights;
             return o;
           }),
           py::arg("max_depth") = 64, py::arg("time_limit") = 0.0, py::arg("node_limit") = 0,
           py::arg("alphabeta") = true, py::arg("use_tt") = true, py::arg("use_ordering") = true,
           py::arg("use_quiescence") = true, py::arg("repetition_limit") = 3, py::arg("weights") = EvalWeights{})
      .def_readwrite("max_depth", &SearchOptions::max_depth)
      .def_readwrite("time_limit", &SearchOptions::time_limit)
      .def_readwrite("node_limit", &SearchOptions::node_limit)
      .def_readwrite("alphabeta", &SearchOptions::alphabeta)
      .def_readwrite("use_tt", &SearchOptions::use_tt)
      .def_readwrite("use_ordering", &SearchOptions::use_ordering)
      .def_readwrite("use_quiescence", &SearchOptions::use_quiescence)
      .def_readwrite("repetition_limit", &SearchOptions::repetition_limit)
      .def_readwrite("weights", &SearchOptions::weights);

  py::class_<SearchResult>(m, "SearchResult")
      .def_property_readonly("best_move", [](const SearchResult& r) -> py::object {
        return r.best_move.is_valid() ? py::cast(r.best_move) : py::none();
      })
      .def_readonly("score", &SearchResult::score)
      .def_readonly("depth", &SearchResult::depth)
      .def_readonly("nodes", &SearchResult::nodes)
      .def_readonly("seconds", &SearchResult::seconds)
      .def_readonly("pv", &SearchResult::pv)
      .def_readonly("stopped", &SearchResult::stopped)
      .def("__repr__", [](const SearchResult& r) {
        return "SearchResult(best_move=" + r.best_move.to_string() + ", score=" + std::to_string(r.score) +
               ", depth=" + std::to_string(r.depth) + ", nodes=" + std::to_string(r.nodes) + ")";
      });

  py::class_<RootMoveScore>(m, "RootMoveScore")
      .def_readonly("move", &RootMoveScore::move)
      .def_readonly("score", &RootMoveScore::score)
      .def("__repr__", [](const RootMoveScore& r) {
        return "RootMoveScore(" + r.move.to_string() + ", " + std::to_string(r.score) + ")";
      });

  py::class_<Searcher>(m, "Searcher")
      .def(py::init<int>(), py::arg("tt_size_log2") = 20)
      .def("search", &Searcher::search, py::arg("position"), py::arg("history") = std::vector<uint64_t>{},
           py::arg("options") = SearchOptions{}, py::call_guard<py::gil_scoped_release>())
      .def("search_game", [](Searcher& s, const Game& g, SearchOptions opt) {
            opt.repetition_limit = g.repetition_limit();
            py::gil_scoped_release release;
            return s.search(g.position(), g.keys(), opt);
          }, py::arg("game"), py::arg("options") = SearchOptions{},
          "対局中の局面を探索する（それまでの手順を千日手の判定に使う）")
      .def("analyze", &Searcher::analyze, py::arg("position"), py::arg("history") = std::vector<uint64_t>{},
           py::arg("depth") = 6, py::arg("options") = SearchOptions{}, py::call_guard<py::gil_scoped_release>())
      .def("analyze_game", [](Searcher& s, const Game& g, int depth, SearchOptions opt) {
            opt.repetition_limit = g.repetition_limit();
            py::gil_scoped_release release;
            return s.analyze(g.position(), g.keys(), depth, opt);
          }, py::arg("game"), py::arg("depth") = 6, py::arg("options") = SearchOptions{})
      .def("clear", &Searcher::clear);

  // ---- 完全解析 ----
  py::class_<PerfectValue> pv(m, "PerfectValue");
  py::enum_<PerfectValue::Outcome>(pv, "Outcome")
      .value("UNKNOWN", PerfectValue::UNKNOWN)
      .value("WIN", PerfectValue::WIN)
      .value("LOSS", PerfectValue::LOSS)
      .value("NOT_IN_TABLE", PerfectValue::NOT_IN_TABLE);
  pv.def_readonly("outcome", &PerfectValue::outcome)
      .def_readonly("distance", &PerfectValue::distance)
      .def("__repr__", [](const PerfectValue& v) {
        static const char* names[] = {"UNKNOWN", "WIN", "LOSS", "NOT_IN_TABLE"};
        return std::string("PerfectValue(") + names[v.outcome] + ", " + std::to_string(v.distance) + ")";
      });

  py::class_<MoveValue>(m, "MoveValue")
      .def_readonly("move", &MoveValue::move)
      .def_readonly("value", &MoveValue::value)
      .def("__repr__", [](const MoveValue& mv) {
        static const char* names[] = {"UNKNOWN", "WIN", "LOSS", "NOT_IN_TABLE"};
        return "MoveValue(" + mv.move.to_string() + ", " + names[mv.value.outcome] + ", " +
               std::to_string(mv.value.distance) + ")";
      });

  py::class_<SolveStats>(m, "SolveStats")
      .def_readonly("positions", &SolveStats::positions)
      .def_readonly("wins", &SolveStats::wins)
      .def_readonly("losses", &SolveStats::losses)
      .def_readonly("unknown", &SolveStats::unknown)
      .def_readonly("max_distance", &SolveStats::max_distance)
      .def_readonly("enum_passes", &SolveStats::enum_passes)
      .def_readonly("enum_seconds", &SolveStats::enum_seconds)
      .def_readonly("retro_seconds", &SolveStats::retro_seconds)
      .def_readonly("start_value", &SolveStats::start_value);

  py::class_<PerfectTable>(m, "PerfectTable")
      .def_static("load", &PerfectTable::load, py::arg("path"), py::call_guard<py::gil_scoped_release>())
      .def("save", &PerfectTable::save, py::arg("path"), py::call_guard<py::gil_scoped_release>())
      .def("__len__", &PerfectTable::size)
      .def("probe", &PerfectTable::probe, py::arg("position"), "局面の結果（手番側から見て）")
      .def("move_values", &PerfectTable::move_values, py::arg("position"),
           "合法手それぞれの結果（その手を指した側から見て）")
      .def("best_moves", [](const PerfectTable& t, int threads, bool as_rank) {
            std::vector<uint8_t> v;
            {
              py::gil_scoped_release release;
              v = t.best_moves(threads, as_rank);
            }
            return py::bytes(reinterpret_cast<const char*>(v.data()), v.size());
          }, py::arg("threads") = 0, py::arg("as_rank") = false,
          "各局面の最善手を、表の並び順で bytes として返す。正規化した向きでの Move.id か、"
          "as_rank=True なら table_move_order() での順位。255 は合法手なし");

  m.def("solve", [](const Position& start, int table_log2, bool verbose) {
        SolveStats st;
        PerfectTable t;
        {
          py::gil_scoped_release release;
          t = solve(start, table_log2, &st, verbose);
        }
        return py::make_tuple(std::move(t), st);
      }, py::arg("start"), py::arg("table_log2") = 29, py::arg("verbose") = false,
      "start から到達できる全局面を解き、(PerfectTable, SolveStats) を返す");
  m.def("unmoves", &unmoves, py::arg("position"));

  py::module_ k = m.def_submodule("kyoto", "Kyoto Shogi core engine (C++)");
  bind_kyoto(k);

  // ---- 強化学習（AlphaZero型の MCTS と、ネットの入力の作成）----
  rl_bind::bind_aznet(m);
  rl_bind::bind_rl<rl::DobutsuTraits>(m);
  rl_bind::bind_rl<rl::KyotoTraits>(k);
}
