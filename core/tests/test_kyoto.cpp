// 京都将棋のC++コアのテスト
#include <cstdio>
#include <stdexcept>
#include <string>

#include "kyoto/eval.hpp"
#include "kyoto/game.hpp"
#include "kyoto/position.hpp"
#include "kyoto/search.hpp"

using namespace kyoto;

namespace {

int g_checks = 0;
int g_failures = 0;

#define CHECK(cond)                                                                 \
  do {                                                                              \
    ++g_checks;                                                                     \
    if (!(cond)) {                                                                  \
      std::fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); \
      ++g_failures;                                                                 \
    }                                                                               \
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

bool has_move(const Position& p, const char* s) { return p.is_legal(Move::parse(s)); }

void test_initial() {
  const Position p = Position::initial();
  CHECK(p.to_string() == "pgkst/5/5/5/TSKGP b -");
  CHECK(p.side_to_move() == SENTE);
  CHECK(p.king_square(SENTE) == parse_square("C5"));
  CHECK(p.king_square(GOTE) == parse_square("C1"));
  CHECK(cell_face(p.cell(parse_square("A5"))) == TOKIN);
  CHECK(cell_face(p.cell(parse_square("E1"))) == TOKIN);
  CHECK(cell_color(p.cell(parse_square("E1"))) == GOTE);
  CHECK(!p.in_check());
  CHECK(p.status() == Status::ONGOING);
  CHECK(Position::from_string(p.to_string()) == p);
  CHECK_THROWS(Position::from_string("pgkst/5/5/5/TSGGP b -"));  // 先手の玉がない
  CHECK_THROWS(Position::from_string("pgkst/5/5/5/TSKGP x -"));
  CHECK_THROWS(Position::from_string("pgkst/5/5/TSKGP b -"));
}

void test_move_notation() {
  CHECK(Move::parse("C5C4").to_string() == "C5C4");
  CHECK(Move::parse("R*C3").to_string() == "R*C3");
  CHECK(Move::parse("r*C3") == Move::parse("R*C3"));
  CHECK(Move::parse("R*C3").drop_face() == ROOK);
  CHECK(Move::board(24, 0).id() == 24 * 25);
  CHECK(Move::drop(KNIGHT, 24).id() == kNumActions - 1);
  CHECK_THROWS(Move::parse("K*C3"));
  CHECK_THROWS(Move::parse("F5C4"));
}

void test_flip_and_capture() {
  Position p = Position::initial();
  // 歩が前に進むと飛になる
  p = p.after(Move::parse("E5E4"));
  CHECK(cell_face(p.cell(parse_square("E4"))) == ROOK);
  CHECK(cell_color(p.cell(parse_square("E4"))) == SENTE);
  CHECK(p.side_to_move() == GOTE);
  // 後手の歩（A1）が進むと飛になる
  p = p.after(Move::parse("A1A2"));
  CHECK(cell_face(p.cell(parse_square("A2"))) == ROOK);
  // 先手の飛（E4）が E1 のとを取ると、歩に戻り、と香を持ち駒にする
  CHECK(has_move(p, "E4E1"));
  p = p.after(Move::parse("E4E1"));
  CHECK(cell_face(p.cell(parse_square("E1"))) == PAWN);
  CHECK(p.hand(SENTE, hand_kind(TOKIN)) == 1);
  // 持ち駒は、どちらの面でも打てる
  p = p.after(Move::parse("A2A3"));
  CHECK(has_move(p, "T*C3"));
  CHECK(has_move(p, "L*C3"));
  CHECK(!has_move(p, "P*C3"));
  const Position q = p.after(Move::parse("L*C3"));
  CHECK(cell_face(q.cell(parse_square("C3"))) == LANCE);
  CHECK(q.hand(SENTE, hand_kind(TOKIN)) == 0);
  // 玉は裏返らない
  const Position k = Position::initial().after(Move::parse("C5C4"));
  CHECK(cell_face(k.cell(parse_square("C4"))) == KING);
}

void test_dead_drops_allowed() {
  // 行き所のない駒も打てる（歩・香を1段目、桂を2段目まで）
  const Position p = Position::from_string("2k2/5/5/5/2K2 b PTG");
  CHECK(has_move(p, "P*A1"));
  CHECK(has_move(p, "L*A1"));
  CHECK(has_move(p, "N*A2"));
}

void test_check_rules() {
  // 自玉に利きのあるマスへ玉は動けない。王手を放っておく手も指せない
  const Position p = Position::from_string("k1r2/5/5/5/2K2 b -");  // 後手の飛が C 列で王手
  CHECK(p.in_check());
  CHECK(!has_move(p, "C5C4"));
  CHECK(has_move(p, "C5B5"));
  CHECK(has_move(p, "C5D4"));
  // 飛び駒は駒に当たると止まる
  const Position q = Position::from_string("k1r2/5/2P2/5/2K2 b -");
  CHECK(!q.in_check());
}

void test_checkmate() {
  // 後手玉が A1、先手の と が B3。金を A2 に打つと詰み
  const Position p = Position::from_string("k4/5/1T3/5/4K b G");
  CHECK(p.status() == Status::ONGOING);
  const Position mated = p.after(Move::parse("G*A2"));
  CHECK(mated.in_check());
  CHECK(mated.legal_moves().empty());
  CHECK(mated.status() == Status::SENTE_WIN);

  Game g(p);
  g.play(Move::parse("G*A2"));
  CHECK(g.is_over());
  CHECK(g.result() == Status::SENTE_WIN);
  CHECK(g.end_reason() == EndReason::CHECKMATE);
  g.undo();
  CHECK(!g.is_over());
}

void test_repetition() {
  Game g;
  // 両者の玉が行って戻る（4手で同じ局面）。3回目の同じ局面を作った側の負け
  const char* cycle[] = {"C5C4", "C1C2", "C4C5", "C2C1"};
  for (int i = 0; i < 4; ++i) g.play(Move::parse(cycle[i]));
  CHECK(g.repetition_count(g.position().key()) == 2);
  for (int i = 0; i < 3; ++i) g.play(Move::parse(cycle[i]));
  CHECK(g.would_lose_by_repetition(Move::parse("C2C1")));
  g.play(Move::parse("C2C1"));
  CHECK(g.is_over());
  CHECK(g.end_reason() == EndReason::REPETITION);
  CHECK(g.result() == Status::SENTE_WIN);  // 3回目を作ったのは後手
}

void test_keys_and_rotation() {
  const Position a = Position::initial();
  const Position b = a.after(Move::parse("E5E4")).after(Move::parse("A1A2"));
  const Position c = a.after(Move::parse("E5E4")).after(Move::parse("A1A2"));
  CHECK(b.key() == c.key());
  CHECK(a.key() != b.key());
  // 初期局面は回しても同じ（手番だけ入れ替わる）
  const Position r = a.rotated();
  CHECK(r.side_to_move() == GOTE);
  CHECK(r.rotated() == a);
  CHECK(perft(b, 2) == perft(b.rotated(), 2));
}

void test_perft() {
  // tests/reference_kyoto.py（素朴なPython実装）で求めた値
  const Position p = Position::initial();
  CHECK(perft(p, 1) == 12);
  CHECK(perft(p, 2) == 137);
  CHECK(perft(p, 3) == 1636);
  CHECK(perft(p, 4) == 18268);
  CHECK(perft(p, 5) == 225903);
}

void test_search() {
  Searcher s(16);
  SearchOptions opt;
  opt.max_depth = 3;
  const Position p = Position::from_string("k4/5/1T3/5/4K b G");
  const SearchResult r = s.search(p, {}, opt);
  CHECK(r.score == kMate - 1);
  CHECK(p.after(r.best_move).legal_moves().empty());

  // Minimax と AlphaBeta は同じ評価値になる
  SearchOptions mm;
  mm.max_depth = 2;
  mm.alphabeta = false;
  SearchOptions ab = mm;
  ab.alphabeta = true;
  ab.use_quiescence = false;
  const Position q = Position::initial().after(Move::parse("E5E4"));
  CHECK(s.search(q, {}, mm).score == s.search(q, {}, ab).score);

  // 初期局面から深さ3で読める
  opt.max_depth = 3;
  const SearchResult init = s.search(Position::initial(), {}, opt);
  CHECK(init.best_move.is_valid());
  CHECK(Position::initial().is_legal(init.best_move));
  const auto rows = s.analyze(Position::initial(), {}, 2, opt);
  CHECK(int(rows.size()) == Position::initial().legal_moves().size());
}

}  // namespace

int main() {
  test_initial();
  test_move_notation();
  test_flip_and_capture();
  test_dead_drops_allowed();
  test_check_rules();
  test_checkmate();
  test_repetition();
  test_keys_and_rotation();
  test_perft();
  test_search();
  std::printf("%d checks, %d failures\n", g_checks, g_failures);
  return g_failures == 0 ? 0 : 1;
}
