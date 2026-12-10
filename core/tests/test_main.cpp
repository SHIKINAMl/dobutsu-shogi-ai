// C++コアのテスト（外部ライブラリなしの小さなテスト）
#include <algorithm>
#include <cstdio>
#include <filesystem>
#include <iterator>
#include <set>
#include <stdexcept>
#include <string>

#include "dobutsu/eval.hpp"
#include "dobutsu/game.hpp"
#include "dobutsu/search.hpp"
#include "dobutsu/solver.hpp"
#include "dobutsu/position.hpp"

using namespace dobutsu;

namespace {

int g_checks = 0;
int g_failures = 0;

#define CHECK(cond)                                                              \
  do {                                                                           \
    ++g_checks;                                                                  \
    if (!(cond)) {                                                               \
      std::fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); \
      ++g_failures;                                                              \
    }                                                                            \
  } while (0)

#define CHECK_THROWS(expr)            \
  do {                                \
    bool thrown = false;              \
    try {                             \
      (void)(expr);                   \
    } catch (const std::exception&) { \
      thrown = true;                  \
    }                                 \
    CHECK(thrown);                    \
  } while (0)

std::set<std::string> move_strings(const Position& p) {
  std::set<std::string> out;
  for (Move m : p.legal_moves()) out.insert(m.to_string());
  return out;
}

Position play(const Position& p, const char* move) { return p.after(Move::parse(move)); }

void test_initial_position() {
  const Position p = Position::initial();
  CHECK(p.to_string() == "gle/1c1/1C1/ELG b -");
  CHECK(p.side_to_move() == SENTE);
  CHECK(p.status() == Status::ONGOING);
  CHECK(p.lion_square(SENTE) == parse_square("B4"));
  CHECK(p.lion_square(GOTE) == parse_square("B1"));
  CHECK((move_strings(p) == std::set<std::string>{"B3B2", "B4A3", "B4C3", "C4C3"}));
}

void test_string_round_trip() {
  for (const char* s : {"gle/1c1/1C1/ELG b -", "g1e/1l1/1C1/ELG w C", "3/1l1/1L1/3 b GGEEcc",
                        "Hl1/3/3/1L1 w -", "1l1/3/3/1L1 b Cc"}) {
    CHECK(Position::from_string(s).to_string() == s);
  }
  CHECK_THROWS(Position::from_string("gle/1c1/1C1 b -"));      // 段が足りない
  CHECK_THROWS(Position::from_string("gle/1c1/1C1/ELG x -"));  // 手番が不正
  CHECK_THROWS(Position::from_string("gle/1c1/1C1/ELG b CC")); // ヒヨコが3枚以上
  CHECK_THROWS(Position::from_string("gll/1c1/1C1/E1G b -"));  // ライオンが2枚
  CHECK_THROWS(Position::from_string("gle/1c1/1C1/ELG b L"));  // ライオンは持ち駒にならない
}

void test_move_notation() {
  CHECK(Move::parse("B3B2").to_string() == "B3B2");
  CHECK(Move::parse("C*B2").to_string() == "C*B2");
  CHECK(Move::parse("b3b2") == Move::parse("B3B2"));
  CHECK(Move::parse("A1A2").id() == 0 * kSquares + 3);
  CHECK(Move::parse("E*C4").id() == (kSquares + ELEPHANT) * kSquares + 11);
  CHECK_THROWS(Move::parse("D1A1"));
  CHECK_THROWS(Move::parse("L*A1"));
  CHECK_THROWS(Move::parse("A1A1"));
  for (int id = 0; id < kNumActions; ++id) {
    Move m = Move::from_id(id);
    if (!m.is_drop() && m.from() == m.to()) continue;
    CHECK(Move::parse(m.to_string()) == m);
  }
}

void test_capture_and_promotion() {
  // ヒヨコでヒヨコを取る → 持ち駒になる
  Position p = play(Position::initial(), "B3B2");
  CHECK(p.to_string() == "gle/1C1/3/ELG w C");

  // ヒヨコが最奥に進むとニワトリになる
  p = play(Position::from_string("2l/C2/3/1L1 b -"), "A2A1");
  CHECK(p.to_string() == "H1l/3/3/1L1 w -");

  // ニワトリを取るとヒヨコとして持ち駒になる
  p = play(Position::from_string("Hl1/3/3/1L1 w -"), "B1A1");
  CHECK(p.to_string() == "l2/3/3/1L1 b c");

  // 打ったヒヨコは最奥でも成らない
  p = play(Position::from_string("1l1/3/3/1L1 b C"), "C*A1");
  CHECK(p.to_string() == "Cl1/3/3/1L1 w -");
  for (const std::string& m : move_strings(play(p, "B1B2"))) CHECK(m.rfind("A1", 0) != 0);  // A1のヒヨコは動けない
}

void test_catch() {
  // ライオンを取ったら勝ち
  Position p = play(Position::from_string("1l1/1G1/3/1L1 b -"), "B2B1");
  CHECK(p.status() == Status::SENTE_WIN);
  CHECK(p.legal_moves().empty());
}

void test_try() {
  // トライ成功: 相手がライオンを取れなければ、相手の次の手のあとで勝ち
  Position p = play(Position::from_string("3/L2/1l1/3 b -"), "A2A1");
  CHECK(p.status() == Status::ONGOING);
  p = play(p, "B3C3");
  CHECK(p.status() == Status::SENTE_WIN);

  // トライ失敗: 入ったマスで取られる
  p = play(Position::from_string("1g1/L2/2l/3 b -"), "A2A1");
  CHECK(p.status() == Status::ONGOING);
  CHECK(move_strings(p).count("B1A1") == 1);
  p = play(p, "B1A1");
  CHECK(p.status() == Status::GOTE_WIN);

  // 後手のトライ
  p = play(Position::from_string("3/1L1/2l/3 w -"), "C3C4");
  CHECK(p.status() == Status::ONGOING);
  p = play(p, "B2A2");
  CHECK(p.status() == Status::GOTE_WIN);
}

void test_symmetry_keys() {
  const Position p = Position::initial();
  // 初期局面は点対称なので、180度回すと手番だけが入れ替わる
  CHECK(p.rotated().to_string() == "gle/1c1/1C1/ELG w -");
  CHECK(p.rotated().rotated() == p);
  CHECK(p.mirrored().mirrored() == p);
  CHECK(p.key() != p.rotated().key());
  CHECK(p.canonical_key() == p.rotated().canonical_key());
  CHECK(p.canonical_key() == p.mirrored().canonical_key());
  const Position q = play(p, "C4C3");
  CHECK(q.canonical_key() == q.rotated().canonical_key());
  CHECK(q.canonical_key() == q.mirrored().canonical_key());
  CHECK(q.canonical_key() != p.canonical_key());
}

void test_perft() {
  // tests/reference_rules.py（素朴なPython実装）で求めた値
  const uint64_t expected[] = {1, 4, 17, 123, 976, 8122, 72004, 639056, 5723667, 50959908};
  const Position p = Position::initial();
  for (int d = 0; d < int(std::size(expected)); ++d) CHECK(perft(p, d) == expected[d]);
}

void test_repetition() {
  Game g;
  const char* cycle[] = {"C4C3", "A1A2", "C3C4", "A2A1"};
  for (int round = 0; round < 2; ++round) {
    for (int i = 0; i < 4; ++i) {
      CHECK(!g.is_over());
      if (round == 1 && i == 3) CHECK(g.would_lose_by_repetition(Move::parse(cycle[i])));
      g.play(Move::parse(cycle[i]));
    }
  }
  // 初期局面が3回目に現れた → その局面を作った後手の負け
  CHECK(g.is_over());
  CHECK(g.result() == Status::SENTE_WIN);
  CHECK(g.end_reason() == EndReason::REPETITION);
  CHECK_THROWS(g.play(Move::parse("C4C3")));

  g.undo();
  CHECK(!g.is_over());
  CHECK(g.repetition_count(Position::initial().key()) == 2);

  // 千日手なしの設定
  Game free_game(Position::initial(), 0);
  for (int round = 0; round < 3; ++round)
    for (const char* m : cycle) free_game.play(Move::parse(m));
  CHECK(!free_game.is_over());
}

void test_game_end_reason() {
  Game g(Position::from_string("1l1/1G1/3/1L1 b -"));
  CHECK_THROWS(g.play(Move::parse("B2C3")));  // 動けないマス
  g.play(Move::parse("B2B1"));
  CHECK(g.result() == Status::SENTE_WIN);
  CHECK(g.end_reason() == EndReason::CATCH);

  Game t(Position::from_string("3/L2/1l1/3 b -"));
  t.play(Move::parse("A2A1"));
  t.play(Move::parse("B3C3"));
  CHECK(t.result() == Status::SENTE_WIN);
  CHECK(t.end_reason() == EndReason::TRY);
}

// ---- 評価関数・探索 ----

uint64_t g_rng = 88172645463325252ull;
uint64_t next_rand() {
  g_rng ^= g_rng << 13;
  g_rng ^= g_rng >> 7;
  g_rng ^= g_rng << 17;
  return g_rng;
}

// 初期局面からランダムに指して、決着していない局面を作る
Position random_position(int plies) {
  for (;;) {
    Position p = Position::initial();
    bool ok = true;
    for (int i = 0; i < plies; ++i) {
      MoveList ml = p.legal_moves();
      if (ml.empty()) {
        ok = false;
        break;
      }
      p = p.after(ml[int(next_rand() % uint64_t(ml.size()))]);
    }
    if (ok && !p.is_terminal()) return p;
  }
}

void test_evaluate() {
  // 初期局面は点対称なので評価値 0
  CHECK(evaluate(Position::initial()) == 0);
  // ライオンを取れる → 静的に勝ち
  CHECK(evaluate(Position::from_string("1l1/1G1/3/1L1 b -")) == kKnownWin);
  // 相手のトライを止められない → 静的に負け
  CHECK(evaluate(Position::from_string("3/1L1/3/2l b -")) == -kKnownWin);
  // 取られない最奥へライオンが動ける → 静的に勝ち
  CHECK(evaluate(Position::from_string("3/L2/2l/3 b -")) == kKnownWin - 1);
  // 持ち駒が多いほうが有利
  CHECK(evaluate(Position::from_string("1l1/3/3/1L1 b G")) > 0);
  CHECK(evaluate(Position::from_string("1l1/3/3/1L1 w G")) < 0);
}

void test_search_finds_wins() {
  Searcher s(16);
  SearchOptions opt;
  opt.max_depth = 6;

  // ライオンを取って1手で勝ち
  SearchResult r = s.search(Position::from_string("1l1/1G1/3/1L1 b -"), {}, opt);
  CHECK(r.best_move == Move::parse("B2B1"));
  CHECK(r.score == kMate - 1);

  // トライ: A2A1 と入り、相手の次の手のあとで勝ち（2手）
  r = s.search(Position::from_string("3/L2/2l/3 b -"), {}, opt);
  CHECK(r.best_move == Move::parse("A2A1"));
  CHECK(r.score == kMate - 2);
  CHECK(!r.pv.empty() && r.pv[0] == r.best_move);

  // 決着した局面では手を返さない
  r = s.search(Position::from_string("1G1/3/3/1L1 w -"), {}, opt);
  CHECK(!r.best_move.is_valid());
  CHECK(r.score == -kMate);
}

void test_alphabeta_matches_minimax() {
  // αβ枝刈りは「結果を変えずに読む量だけを減らす」ことを確かめる
  Searcher s(16);
  for (int trial = 0; trial < 40; ++trial) {
    const Position p = random_position(2 + int(next_rand() % 10));
    for (int depth = 1; depth <= 4; ++depth) {
      SearchOptions mm;
      mm.max_depth = depth;
      mm.alphabeta = false;
      SearchOptions ab;
      ab.max_depth = depth;
      ab.use_tt = false;
      ab.use_quiescence = false;
      SearchOptions ab_plain = ab;
      ab_plain.use_ordering = false;

      s.clear();
      const SearchResult r_mm = s.search(p, {}, mm);
      s.clear();
      const SearchResult r_ab = s.search(p, {}, ab);
      s.clear();
      const SearchResult r_plain = s.search(p, {}, ab_plain);
      CHECK(r_mm.score == r_ab.score);
      CHECK(r_mm.score == r_plain.score);
      CHECK(r_ab.nodes <= r_mm.nodes);
      CHECK(r_plain.nodes <= r_mm.nodes);
    }
  }
}

void test_search_limits() {
  Searcher s(16);
  SearchOptions opt;
  opt.time_limit = 0.05;
  const SearchResult r = s.search(Position::initial(), {}, opt);
  CHECK(r.best_move.is_valid());
  CHECK(Position::initial().is_legal(r.best_move));
  CHECK(r.depth >= 1);
  CHECK(r.seconds < 1.0);

  SearchOptions by_nodes;
  by_nodes.node_limit = 5000;
  const SearchResult r2 = s.search(Position::initial(), {}, by_nodes);
  CHECK(r2.best_move.is_valid());
  CHECK(r2.nodes <= 5000 + 100);
}

void test_analyze_and_repetition() {
  // 千日手の直前: 後手が A2A1 と指すと初期局面が3回目になり、後手の負け
  Game g;
  const char* cycle[] = {"C4C3", "A1A2", "C3C4", "A2A1", "C4C3", "A1A2", "C3C4"};
  for (const char* m : cycle) g.play(Move::parse(m));
  Searcher s(16);
  SearchOptions opt;
  const auto scores = s.analyze(g.position(), g.keys(), 3, opt);
  CHECK(int(scores.size()) == g.position().legal_moves().size());
  for (size_t i = 1; i < scores.size(); ++i) CHECK(scores[i - 1].score >= scores[i].score);
  bool found = false;
  for (const auto& rs : scores) {
    if (rs.move == Move::parse("A2A1")) {
      found = true;
      CHECK(rs.score == -(kMate - 1));
    }
  }
  CHECK(found);
  // 千日手を考えない設定なら負けにはならない
  SearchOptions no_rep;
  no_rep.repetition_limit = 0;
  for (const auto& rs : s.analyze(g.position(), g.keys(), 3, no_rep))
    if (rs.move == Move::parse("A2A1")) CHECK(rs.score > -kMateBound);

  // 探索も千日手負けの手は選ばない
  const SearchResult r = s.search(g.position(), g.keys(), [] {
    SearchOptions o;
    o.max_depth = 4;
    return o;
  }());
  CHECK(!(r.best_move == Move::parse("A2A1")));
}

// ---- 完全解析 ----

void test_from_key() {
  for (int i = 0; i < 300; ++i) {
    const Position p = random_position(int(next_rand() % 30));
    CHECK(Position::from_key(p.key()) == p);
    CHECK(Position::from_parts(p.cells(), p.hands(), p.side_to_move()) == p);
  }
}

void test_unmoves_consistent() {
  // 前向きの手と戻し手が、ちょうど逆の関係になっていること
  for (int i = 0; i < 400; ++i) {
    const Position q = random_position(int(next_rand() % 30));
    // q から指せる手 → その局面の戻し手に q が含まれる
    for (Move m : q.legal_moves()) {
      const Position c = q.after(m);
      if (c.is_terminal()) continue;
      const auto us = unmoves(c);
      CHECK(std::find(us.begin(), us.end(), q) != us.end());
    }
    // q の戻し手 u（決着していないもの）→ u から1手で q になる
    for (const Position& u : unmoves(q)) {
      if (u.is_terminal()) continue;
      bool ok = false;
      for (Move m : u.legal_moves())
        if (u.after(m) == q) ok = true;
      CHECK(ok);
    }
  }
}

void test_solver_small() {
  // ライオンとヒヨコだけの小さな開始局面を完全に解き、AlphaBeta の読み切りと照らし合わせる
  const Position start = Position::from_string("1l1/1c1/1C1/1L1 b -");
  SolveStats st;
  const PerfectTable table = solve(start, 22, &st, false);
  CHECK(st.positions > 1000);
  CHECK(st.positions == st.wins + st.losses + st.unknown);
  CHECK(table.size() == st.positions);
  CHECK(st.start_value.outcome != PerfectValue::NOT_IN_TABLE);

  // 保存と読み込み
  const auto path = (std::filesystem::temp_directory_path() / "dobutsu_test_table.bin").string();
  table.save(path);
  const PerfectTable loaded = PerfectTable::load(path);
  std::filesystem::remove(path);
  CHECK(loaded.size() == table.size());

  Searcher searcher(16);
  int checked_mates = 0;
  for (int trial = 0; trial < 300; ++trial) {
    // 開始局面からランダムに進めた局面
    Position p = start;
    const int plies = int(next_rand() % 20);
    for (int i = 0; i < plies && !p.is_terminal(); ++i) {
      const MoveList ml = p.legal_moves();
      p = p.after(ml[int(next_rand() % uint64_t(ml.size()))]);
    }
    if (p.is_terminal() || p.legal_moves().empty()) continue;
    const PerfectValue v = table.probe(p);
    // 「ライオンを取れるのに取らなかった」先の局面は表に入れていない
    if (v.outcome == PerfectValue::NOT_IN_TABLE) continue;
    CHECK(loaded.probe(p).outcome == v.outcome && loaded.probe(p).distance == v.distance);

    // 子局面の結果との整合性
    int best_win = 1 << 30, worst_loss = 0, n_win = 0, n_unknown = 0;
    for (const MoveValue& mv : table.move_values(p)) {
      if (mv.value.outcome == PerfectValue::WIN) {
        ++n_win;
        best_win = std::min(best_win, mv.value.distance);
      } else if (mv.value.outcome == PerfectValue::LOSS) {
        worst_loss = std::max(worst_loss, mv.value.distance);
      } else {
        ++n_unknown;
      }
    }
    if (v.outcome == PerfectValue::WIN) CHECK(n_win > 0 && best_win == v.distance);
    if (v.outcome == PerfectValue::LOSS) CHECK(n_win == 0 && n_unknown == 0 && worst_loss == v.distance);
    if (v.outcome == PerfectValue::UNKNOWN) CHECK(n_win == 0 && n_unknown > 0);

    // AlphaBeta で読み切った結果と一致する（千日手なし・静止探索なしで比べる）
    SearchOptions opt;
    opt.use_quiescence = false;
    opt.use_tt = false;
    opt.repetition_limit = 0;
    if (v.outcome != PerfectValue::UNKNOWN && v.distance <= 7) {
      opt.max_depth = v.distance;
      const SearchResult r = searcher.search(p, {}, opt);
      const int expected = v.outcome == PerfectValue::WIN ? kMate - v.distance : -(kMate - v.distance);
      CHECK(r.score == expected);
      ++checked_mates;
    } else {
      opt.max_depth = 6;
      const SearchResult r = searcher.search(p, {}, opt);
      CHECK(std::abs(r.score) < kMateBound);  // 6手以内の勝ち負けはない
    }
  }
  CHECK(checked_mates > 20);
}

}  // namespace

int main() {
  test_initial_position();
  test_string_round_trip();
  test_move_notation();
  test_capture_and_promotion();
  test_catch();
  test_try();
  test_symmetry_keys();
  test_perft();
  test_repetition();
  test_game_end_reason();
  test_evaluate();
  test_search_finds_wins();
  test_alphabeta_matches_minimax();
  test_search_limits();
  test_analyze_and_repetition();
  test_from_key();
  test_unmoves_consistent();
  test_solver_small();
  std::printf("%d checks, %d failures\n", g_checks, g_failures);
  return g_failures == 0 ? 0 : 1;
}
