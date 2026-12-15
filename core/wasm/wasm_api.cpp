// ブラウザ版（GitHub Pages）のための入口。Emscripten で WebAssembly にビルドする。
//
// 対局の状態は JavaScript 側が「開始局面 + 指し手の列」として持ち、
// 呼び出しのたびに Game を作り直す（数十手なら一瞬で、状態の食い違いが起きない）。
// 結果はすべて JSON 文字列で返す。画面側の型は web/frontend/src/types.ts と同じ形。
#include <emscripten/bind.h>

#include <chrono>
#include <cstdio>
#include <memory>
#include <random>
#include <sstream>
#include <string>
#include <vector>

#include "dobutsu/eval.hpp"
#include "dobutsu/game.hpp"
#include "dobutsu/position.hpp"
#include "dobutsu/search.hpp"
#include "kyoto/eval.hpp"
#include "kyoto/game.hpp"
#include "kyoto/position.hpp"
#include "kyoto/search.hpp"
#include "rl/az_player.hpp"
#include "rl/net.hpp"
#include "rl/pure_mcts.hpp"

using namespace dobutsu;

namespace {

Searcher& searcher() {
  static Searcher s(18);  // 置換表 2^18 エントリ（約4MB）
  return s;
}

std::mt19937& rng() {
  static std::mt19937 r(12345);
  return r;
}

Game make_game(const std::string& start, const std::string& moves) {
  Game g(start.empty() ? Position::initial() : Position::from_string(start));
  std::istringstream in(moves);
  std::string m;
  while (in >> m) g.play(Move::parse(m));
  return g;
}

std::string q(const std::string& s) { return "\"" + s + "\""; }
const char* side(Color c) { return c == SENTE ? "sente" : "gote"; }
const char* status_name(Status s) {
  return s == Status::ONGOING ? "ongoing" : s == Status::SENTE_WIN ? "sente_win" : "gote_win";
}
const char* reason_name(EndReason r) {
  switch (r) {
    case EndReason::CATCH: return "catch";
    case EndReason::TRY: return "try";
    case EndReason::REPETITION: return "repetition";
    default: return "none";
  }
}

std::string position_json(const Position& p) {
  std::ostringstream o;
  o << "{\"sfen\":" << q(p.to_string()) << ",\"board\":[";
  for (int r = 0; r < kRows; ++r) {
    o << (r ? ",[" : "[");
    for (int c = 0; c < kCols; ++c) {
      if (c) o << ",";
      const Cell x = p.cell(make_square(r, c));
      if (x == kEmpty) {
        o << "null";
      } else {
        o << "{\"piece\":\"" << piece_letter(cell_type(x)) << "\",\"owner\":\"" << side(cell_color(x)) << "\"}";
      }
    }
    o << "]";
  }
  o << "],\"hands\":{";
  for (Color c : {SENTE, GOTE}) {
    o << (c == SENTE ? "" : ",") << q(side(c)) << ":{\"C\":" << p.hand(c, CHICK) << ",\"G\":" << p.hand(c, GIRAFFE)
      << ",\"E\":" << p.hand(c, ELEPHANT) << "}";
  }
  o << "},\"side_to_move\":" << q(side(p.side_to_move())) << ",\"status\":" << q(status_name(p.status())) << "}";
  return o.str();
}

std::string moves_json(const std::vector<Move>& ms) {
  std::string s = "[";
  for (size_t i = 0; i < ms.size(); ++i) s += (i ? "," : "") + q(ms[i].to_string());
  return s + "]";
}

std::string error_json(const std::exception& e) { return std::string("{\"error\":") + q(e.what()) + "}"; }

// ---- 公開する関数 ----

/** 局面の状態（盤、合法手、勝敗、千日手の警告など） */
std::string state(const std::string& start, const std::string& moves) {
  try {
    const Game g = make_game(start, moves);
    const Position& p = g.position();
    std::ostringstream o;
    o << "{\"position\":" << position_json(p) << ",\"positions\":[";
    Position x = g.start_position();
    o << q(x.to_string());
    for (Move m : g.moves()) {
      x = x.after(m);
      o << "," << q(x.to_string());
    }
    std::vector<Move> legal;
    if (!g.is_over()) {
      for (Move m : p.legal_moves()) legal.push_back(m);
    }
    o << "],\"moves\":" << moves_json(g.moves()) << ",\"ply\":" << g.ply() << ",\"legal_moves\":" << moves_json(legal)
      << ",\"result\":" << q(status_name(g.result())) << ",\"end_reason\":" << q(reason_name(g.end_reason()))
      << ",\"repetition_warning\":"
      << (!g.is_over() && g.repetition_count(p.key()) >= g.repetition_limit() - 1 ? "true" : "false") << "}";
    return o.str();
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

/** AI に1手指させる。kind: random / greedy / minimax / alphabeta */
std::string think(const std::string& start, const std::string& moves, const std::string& kind, int depth,
                  double time_limit) {
  try {
    const Game g = make_game(start, moves);
    const Position& p = g.position();
    const MoveList legal = p.legal_moves();
    if (g.is_over() || legal.empty()) return "{\"error\":\"no legal move\"}";
    std::ostringstream o;

    if (kind == "random") {
      const Move m = legal[std::uniform_int_distribution<int>(0, legal.size() - 1)(rng())];
      o << "{\"move\":" << q(m.to_string()) << ",\"score\":null,\"depth\":null,\"nodes\":null,\"seconds\":null,\"pv\":[]}";
      return o.str();
    }
    if (kind == "greedy") {  // 1手読み（Python の GreedyAgent と同じ）
      int best = -kMate - 1;
      std::vector<Move> cands;
      for (Move m : legal) {
        int v;
        if (g.would_lose_by_repetition(m)) {
          v = -kMate;
        } else {
          const Position c = p.after(m);
          v = c.is_terminal() ? (c.status() == win_for(p.side_to_move()) ? kMate : -kMate) : -evaluate(c);
        }
        if (v > best) {
          best = v;
          cands.clear();
        }
        if (v == best) cands.push_back(m);
      }
      const Move m = cands[std::uniform_int_distribution<int>(0, int(cands.size()) - 1)(rng())];
      o << "{\"move\":" << q(m.to_string()) << ",\"score\":" << best << ",\"depth\":1,\"nodes\":" << legal.size()
        << ",\"seconds\":null,\"pv\":[]}";
      return o.str();
    }

    SearchOptions opt;
    opt.max_depth = depth;
    opt.repetition_limit = g.repetition_limit();
    if (kind == "minimax") {
      opt.alphabeta = false;
    } else if (kind == "alphabeta") {
      opt.time_limit = time_limit;
    } else {
      return "{\"error\":\"unknown agent\"}";
    }
    const SearchResult r = searcher().search(p, g.keys(), opt);
    o << "{\"move\":" << q(r.best_move.to_string()) << ",\"score\":" << r.score << ",\"depth\":" << r.depth
      << ",\"nodes\":" << r.nodes << ",\"seconds\":" << r.seconds << ",\"pv\":" << moves_json(r.pv) << "}";
    return o.str();
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

/** 合法手それぞれの評価値（AlphaBeta で depth まで読む） */
std::string analyze(const std::string& start, const std::string& moves, int depth) {
  try {
    const Game g = make_game(start, moves);
    std::ostringstream o;
    o << "[";
    if (!g.is_over()) {
      SearchOptions opt;
      opt.repetition_limit = g.repetition_limit();
      bool first = true;
      for (const RootMoveScore& r : searcher().analyze(g.position(), g.keys(), depth, opt)) {
        o << (first ? "" : ",") << "{\"move\":" << q(r.move.to_string()) << ",\"score\":" << r.score
          << ",\"repetition_loss\":" << (g.would_lose_by_repetition(r.move) ? "true" : "false") << "}";
        first = false;
      }
    }
    o << "]";
    return o.str();
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

std::string hex_key(uint64_t k) {
  char buf[17];
  std::snprintf(buf, sizeof(buf), "%016llx", static_cast<unsigned long long>(k));
  return buf;
}

/**
 * 完全解析の表を引くための情報: 今の局面と、合法手それぞれの子局面の正規化キー（16進）。
 * 子局面で決着する手は terminal に勝敗（指した側から見て "win" / "loss"）を入れる（表を引かなくてよい）。
 */
std::string children(const std::string& start, const std::string& moves) {
  try {
    const Game g = make_game(start, moves);
    const Position& p = g.position();
    std::ostringstream o;
    o << "{\"key\":" << q(hex_key(p.canonical_key())) << ",\"moves\":[";
    if (!g.is_over()) {
      bool first = true;
      for (Move m : p.legal_moves()) {
        const Position c = p.after(m);
        o << (first ? "" : ",") << "{\"move\":" << q(m.to_string()) << ",\"key\":" << q(hex_key(c.canonical_key()))
          << ",\"terminal\":";
        if (c.is_terminal()) {
          o << q(c.status() == win_for(p.side_to_move()) ? "win" : "loss");
        } else {
          o << "null";
        }
        // 相手がすぐ勝てる（ライオンを取れる・トライできる）子局面は、圧縮版の表に入っていない（相手の1手勝ち）
        bool opp_wins_now = false;
        if (!c.is_terminal()) {
          for (Move r : c.legal_moves()) {
            const Position cc = c.after(r);
            if (cc.is_terminal() && cc.status() == win_for(c.side_to_move())) {
              opp_wins_now = true;
              break;
            }
          }
        }
        o << ",\"repetition_loss\":" << (g.would_lose_by_repetition(m) ? "true" : "false")
          << ",\"opp_wins_now\":" << (opp_wins_now ? "true" : "false") << "}";
        first = false;
      }
    }
    o << "]}";
    return o.str();
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

/**
 * 表に保存した最善手（正規化した向きの局面 key で、table_move_order() の並びでの順位 rank）を
 * 指したあとの局面の正規化キー。children() の各手の key と比べれば、実際の局面でどの手に当たるかが分かる。
 */
std::string ranked_child_key(const std::string& key_hex, int rank) {
  try {
    const Position p = Position::from_key(std::stoull(key_hex, nullptr, 16));
    const std::vector<Move> order = table_move_order(p);
    if (rank < 0 || rank >= int(order.size())) return "{\"error\":\"invalid rank\"}";
    return "{\"key\":" + q(hex_key(p.after(order[rank]).canonical_key())) + "}";
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

/**
 * 対局の各局面（開始局面から今まで）の正規化キーと、表を引かなくても分かる情報。
 * [{key, stm: "sente"/"gote", status: "ongoing"/"sente_win"/"gote_win", win_now: 手番側がすぐ勝てるか}]
 * ブラウザ版の形勢グラフで、各局面の結果を表から引くのに使う。
 */
std::string position_keys(const std::string& start, const std::string& moves) {
  try {
    const Game g = make_game(start, moves);
    std::ostringstream o;
    o << "[";
    std::vector<Position> ps{g.start_position()};
    for (Move m : g.moves()) ps.push_back(ps.back().after(m));
    for (size_t i = 0; i < ps.size(); ++i) {
      const Position& p = ps[i];
      bool win_now = false;
      if (!p.is_terminal()) {
        for (Move m : p.legal_moves()) {
          const Position c = p.after(m);
          if (c.is_terminal() && c.status() == win_for(p.side_to_move())) {
            win_now = true;
            break;
          }
        }
      }
      const char* status = !p.is_terminal() ? "ongoing" : (p.status() == win_for(SENTE) ? "sente_win" : "gote_win");
      o << (i ? "," : "") << "{\"key\":" << q(hex_key(p.canonical_key()))
        << ",\"stm\":" << q(p.side_to_move() == SENTE ? "sente" : "gote") << ",\"status\":" << q(status)
        << ",\"win_now\":" << (win_now ? "true" : "false") << "}";
    }
    o << "]";
    return o.str();
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

void seed(unsigned s) { rng().seed(s); }

// ---------------- 強化学習AI（AlphaZero型） ----------------
// 学習したネットの重み（models/alphazero_dobutsu.bin）を JavaScript が読み込んで az_load に渡し、
// az_think で「ネット＋MCTS」で1手を選ぶ。推論も MCTS も C++（core/include/rl/）。

// ゲームごと（0: 動物将棋、1: 京都将棋）の学習したネット
std::unique_ptr<rl::PolicyValueNet>& az_net(int game = 0) {
  static std::unique_ptr<rl::PolicyValueNet> nets[2];
  return nets[game];
}

/** 重みファイルの中身（JavaScript の Uint8Array をそのまま渡す）を読み込む。どちらのゲーム用かはファイルに書いてある。
 *  {ok, game: "dobutsu"/"kyoto"} か {error} */
std::string az_load(const std::string& bytes) {
  try {
    auto net = std::make_unique<rl::PolicyValueNet>(rl::PolicyValueNet::from_bytes(bytes.data(), bytes.size()));
    const int game = net->shape().game;
    if (game != 0 && game != 1) return "{\"error\":\"unknown game in weight file\"}";
    az_net(game) = std::move(net);
    return std::string("{\"ok\":true,\"game\":") + (game == 0 ? "\"dobutsu\"" : "\"kyoto\"") + "}";
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

/** 学習したネットと MCTS で simulations 回読んで1手を選ぶ。think と同じ形の JSON（score は root の価値×1000） */
std::string az_think(const std::string& start, const std::string& moves, int simulations, bool solver) {
  try {
    if (!az_net()) return "{\"error\":\"network is not loaded\"}";
    const Game g = make_game(start, moves);
    if (g.is_over()) return "{\"error\":\"no legal move\"}";
    const auto t0 = std::chrono::steady_clock::now();
    const rl::AZMove<rl::DobutsuTraits> r =
        rl::az_search<rl::DobutsuTraits>(*az_net(), g.position(), g.keys(), simulations, rng()(), 0.0, solver);
    const double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    std::ostringstream o;
    o << "{\"move\":" << q(r.move.to_string()) << ",\"score\":" << int(std::lround(r.q * 1000))
      << ",\"depth\":null,\"proof\":" << r.proof << ",\"dist\":" << r.dist << ",\"nodes\":" << r.visits << ",\"seconds\":" << sec << ",\"pv\":" << moves_json(r.pv) << "}";
    return o.str();
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

// ---------------- 京都将棋 ----------------
// 動物将棋の関数と同じ形の JSON を返す（画面側は同じ型で扱う）

kyoto::Searcher& kyoto_searcher() {
  static kyoto::Searcher s(18);
  return s;
}

kyoto::Game kyoto_game(const std::string& start, const std::string& moves) {
  kyoto::Game g(start.empty() ? kyoto::Position::initial() : kyoto::Position::from_string(start));
  std::istringstream in(moves);
  std::string m;
  while (in >> m) g.play(kyoto::Move::parse(m));
  return g;
}

template <class Moves>
std::string kyoto_moves_json(const Moves& ms) {
  std::string s = "[";
  bool first = true;
  for (const kyoto::Move& m : ms) {
    s += (first ? "" : ",") + q(m.to_string());
    first = false;
  }
  return s + "]";
}

std::string kyoto_position_json(const kyoto::Position& p) {
  std::ostringstream o;
  o << "{\"sfen\":" << q(p.to_string()) << ",\"board\":[";
  for (int r = 0; r < kyoto::kRows; ++r) {
    o << (r ? ",[" : "[");
    for (int c = 0; c < kyoto::kCols; ++c) {
      if (c) o << ",";
      const kyoto::Cell x = p.cell(kyoto::make_square(r, c));
      if (x == kyoto::kEmpty) {
        o << "null";
      } else {
        o << "{\"piece\":\"" << kyoto::face_letter(kyoto::cell_face(x)) << "\",\"owner\":\""
          << side(kyoto::cell_color(x)) << "\"}";
      }
    }
    o << "]";
  }
  o << "],\"hands\":{";
  const char* letters = "PTSG";
  for (Color c : {SENTE, GOTE}) {
    o << (c == SENTE ? "" : ",") << q(side(c)) << ":{";
    for (int k = 0; k < kyoto::kHandKinds; ++k) o << (k ? "," : "") << "\"" << letters[k] << "\":" << p.hand(c, k);
    o << "}";
  }
  o << "},\"side_to_move\":" << q(side(p.side_to_move())) << ",\"status\":" << q(status_name(p.status()))
    << ",\"in_check\":" << (p.in_check() ? "true" : "false") << "}";
  return o.str();
}

std::string kyoto_state(const std::string& start, const std::string& moves) {
  try {
    const kyoto::Game g = kyoto_game(start, moves);
    const kyoto::Position& p = g.position();
    std::ostringstream o;
    o << "{\"position\":" << kyoto_position_json(p) << ",\"positions\":[";
    for (size_t i = 0; i < g.positions().size(); ++i) o << (i ? "," : "") << q(g.positions()[i].to_string());
    std::vector<kyoto::Move> legal;
    if (!g.is_over()) {
      for (kyoto::Move m : p.legal_moves()) legal.push_back(m);
    }
    const char* reason = g.end_reason() == kyoto::EndReason::CHECKMATE    ? "checkmate"
                         : g.end_reason() == kyoto::EndReason::REPETITION ? "repetition"
                                                                           : "none";
    o << "],\"moves\":" << kyoto_moves_json(g.moves()) << ",\"ply\":" << g.ply()
      << ",\"legal_moves\":" << kyoto_moves_json(legal) << ",\"result\":" << q(status_name(g.result()))
      << ",\"end_reason\":" << q(reason) << ",\"repetition_warning\":"
      << (!g.is_over() && g.repetition_count(p.key()) >= g.repetition_limit() - 1 ? "true" : "false") << "}";
    return o.str();
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

std::string kyoto_think(const std::string& start, const std::string& moves, const std::string& kind, int depth,
                        double time_limit) {
  try {
    const kyoto::Game g = kyoto_game(start, moves);
    const kyoto::Position& p = g.position();
    const kyoto::MoveList legal = p.legal_moves();
    if (g.is_over() || legal.empty()) return "{\"error\":\"no legal move\"}";
    std::ostringstream o;
    if (kind == "random") {
      const kyoto::Move m = legal[std::uniform_int_distribution<int>(0, legal.size() - 1)(rng())];
      o << "{\"move\":" << q(m.to_string()) << ",\"score\":null,\"depth\":null,\"nodes\":null,\"seconds\":null,\"pv\":[]}";
      return o.str();
    }
    if (kind == "greedy") {
      int best = -kyoto::kMate - 1;
      std::vector<kyoto::Move> cands;
      for (kyoto::Move m : legal) {
        int v;
        if (g.would_lose_by_repetition(m)) {
          v = -kyoto::kMate;
        } else {
          const kyoto::Position c = p.after(m);
          v = c.is_terminal() ? kyoto::kMate : -kyoto::evaluate(c);
        }
        if (v > best) {
          best = v;
          cands.clear();
        }
        if (v == best) cands.push_back(m);
      }
      const kyoto::Move m = cands[std::uniform_int_distribution<int>(0, int(cands.size()) - 1)(rng())];
      o << "{\"move\":" << q(m.to_string()) << ",\"score\":" << best << ",\"depth\":1,\"nodes\":" << legal.size()
        << ",\"seconds\":null,\"pv\":[]}";
      return o.str();
    }
    kyoto::SearchOptions opt;
    opt.max_depth = depth;
    opt.repetition_limit = g.repetition_limit();
    if (kind == "minimax") {
      opt.alphabeta = false;
    } else if (kind == "alphabeta") {
      opt.time_limit = time_limit;
    } else {
      return "{\"error\":\"unknown agent\"}";
    }
    const kyoto::SearchResult r = kyoto_searcher().search(p, g.keys(), opt);
    o << "{\"move\":" << q(r.best_move.to_string()) << ",\"score\":" << r.score << ",\"depth\":" << r.depth
      << ",\"nodes\":" << r.nodes << ",\"seconds\":" << r.seconds << ",\"pv\":" << kyoto_moves_json(r.pv) << "}";
    return o.str();
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

std::string kyoto_analyze(const std::string& start, const std::string& moves, int depth) {
  try {
    const kyoto::Game g = kyoto_game(start, moves);
    std::ostringstream o;
    o << "[";
    if (!g.is_over()) {
      kyoto::SearchOptions opt;
      opt.repetition_limit = g.repetition_limit();
      bool first = true;
      for (const kyoto::RootMoveScore& r : kyoto_searcher().analyze(g.position(), g.keys(), depth, opt)) {
        o << (first ? "" : ",") << "{\"move\":" << q(r.move.to_string()) << ",\"score\":" << r.score
          << ",\"repetition_loss\":" << (g.would_lose_by_repetition(r.move) ? "true" : "false") << "}";
        first = false;
      }
    }
    o << "]";
    return o.str();
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

/** 京都将棋の強化学習AI（az_think と同じ形の JSON） */
std::string kyoto_az_think(const std::string& start, const std::string& moves, int simulations, bool solver) {
  try {
    if (!az_net(1)) return "{\"error\":\"network is not loaded\"}";
    const kyoto::Game g = kyoto_game(start, moves);
    if (g.is_over()) return "{\"error\":\"no legal move\"}";
    const auto t0 = std::chrono::steady_clock::now();
    const rl::AZMove<rl::KyotoTraits> r =
        rl::az_search<rl::KyotoTraits>(*az_net(1), g.position(), g.keys(), simulations, rng()(), 0.0, solver);
    const double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    std::ostringstream o;
    o << "{\"move\":" << q(r.move.to_string()) << ",\"score\":" << int(std::lround(r.q * 1000))
      << ",\"depth\":null,\"proof\":" << r.proof << ",\"dist\":" << r.dist << ",\"nodes\":" << r.visits << ",\"seconds\":" << sec
      << ",\"pv\":" << kyoto_moves_json(r.pv) << "}";
    return o.str();
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

}  // namespace

/** 純粋な MCTS（ネットなし。でたらめな対局で葉を評価する）で1手を選ぶ。game は 0（動物将棋）か 1（京都将棋）。az_think と同じ形の JSON */
std::string mcts_think(int game, const std::string& start, const std::string& moves, int simulations, int playouts,
                       bool solver) {
  try {
    const auto t0 = std::chrono::steady_clock::now();
    std::ostringstream o;
    auto out = [&](const auto& r, const std::string& pv) {
      const double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
      o << "{\"move\":" << q(r.move.to_string()) << ",\"score\":" << int(std::lround(r.q * 1000))
        << ",\"depth\":null,\"proof\":" << r.proof << ",\"dist\":" << r.dist << ",\"nodes\":" << r.visits
        << ",\"seconds\":" << sec << ",\"pv\":" << pv << "}";
    };
    if (game == 1) {
      const kyoto::Game g = kyoto_game(start, moves);
      if (g.is_over()) return "{\"error\":\"no legal move\"}";
      const auto r = rl::pure_mcts_search<rl::KyotoTraits>(g.position(), g.keys(), simulations, rng()(), 0.0, solver, playouts);
      out(r, kyoto_moves_json(r.pv));
    } else {
      const Game g = make_game(start, moves);
      if (g.is_over()) return "{\"error\":\"no legal move\"}";
      const auto r = rl::pure_mcts_search<rl::DobutsuTraits>(g.position(), g.keys(), simulations, rng()(), 0.0, solver, playouts);
      out(r, moves_json(r.pv));
    }
    return o.str();
  } catch (const std::exception& e) {
    return error_json(e);
  }
}

EMSCRIPTEN_BINDINGS(dobutsu) {
  emscripten::function("state", &state);
  emscripten::function("think", &think);
  emscripten::function("analyze", &analyze);
  emscripten::function("children", &children);
  emscripten::function("ranked_child_key", &ranked_child_key);
  emscripten::function("position_keys", &position_keys);
  emscripten::function("seed", &seed);
  emscripten::function("az_load", &az_load);
  emscripten::function("az_think", &az_think);
  emscripten::function("kyoto_state", &kyoto_state);
  emscripten::function("kyoto_think", &kyoto_think);
  emscripten::function("kyoto_analyze", &kyoto_analyze);
  emscripten::function("kyoto_az_think", &kyoto_az_think);
  emscripten::function("mcts_think", &mcts_think);
}
