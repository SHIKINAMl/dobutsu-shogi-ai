#include "kyoto/position.hpp"

#include <bit>
#include <stdexcept>

namespace kyoto {

namespace {

struct Dir {
  int dr, dc;
};

// 先手から見た向き（dr = -1 が前）。飛び駒は別に扱う
constexpr Dir kGoldDirs[] = {{-1, -1}, {-1, 0}, {-1, 1}, {0, -1}, {0, 1}, {1, 0}};
constexpr Dir kSilverDirs[] = {{-1, -1}, {-1, 0}, {-1, 1}, {1, -1}, {1, 1}};
constexpr Dir kKingDirs[] = {{-1, -1}, {-1, 0}, {-1, 1}, {0, -1}, {0, 1}, {1, -1}, {1, 0}, {1, 1}};
constexpr Dir kKnightDirs[] = {{-2, -1}, {-2, 1}};
constexpr Dir kPawnDirs[] = {{-1, 0}};
constexpr Dir kRookDirs[] = {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
constexpr Dir kBishopDirs[] = {{-1, -1}, {-1, 1}, {1, -1}, {1, 1}};
constexpr Dir kLanceDirs[] = {{-1, 0}};

constexpr bool on_board(int r, int c) { return r >= 0 && r < kRows && c >= 0 && c < kCols; }

template <size_t N>
uint32_t step_attacks(Color c, int sq, const Dir (&dirs)[N]) {
  const int s = c == SENTE ? 1 : -1;
  uint32_t b = 0;
  for (const Dir& d : dirs) {
    const int r = row_of(sq) + d.dr * s, cc = col_of(sq) + d.dc * s;
    if (on_board(r, cc)) b |= square_bit(make_square(r, cc));
  }
  return b;
}

template <size_t N>
uint32_t slide_attacks(Color c, int sq, uint32_t occ, const Dir (&dirs)[N]) {
  const int s = c == SENTE ? 1 : -1;
  uint32_t b = 0;
  for (const Dir& d : dirs) {
    int r = row_of(sq) + d.dr * s, cc = col_of(sq) + d.dc * s;
    while (on_board(r, cc)) {
      const int t = make_square(r, cc);
      b |= square_bit(t);
      if (occ & square_bit(t)) break;  // 駒に当たったら止まる（その駒は取れる）
      r += d.dr * s;
      cc += d.dc * s;
    }
  }
  return b;
}

// 動きが盤の駒によらない面の利きを前もって表にする
struct StepTable {
  uint32_t t[2][kFaces][kSquares]{};
  StepTable() {
    for (Color c : {SENTE, GOTE}) {
      for (int sq = 0; sq < kSquares; ++sq) {
        t[c][PAWN][sq] = step_attacks(c, sq, kPawnDirs);
        t[c][TOKIN][sq] = t[c][GOLD][sq] = step_attacks(c, sq, kGoldDirs);
        t[c][SILVER][sq] = step_attacks(c, sq, kSilverDirs);
        t[c][KNIGHT][sq] = step_attacks(c, sq, kKnightDirs);
        t[c][KING][sq] = step_attacks(c, sq, kKingDirs);
      }
    }
  }
};
const StepTable& steps() {
  static const StepTable t;
  return t;
}

// Zobrist ハッシュ用の乱数（splitmix64 で決まった値を作る）
struct Zobrist {
  uint64_t cell[kSquares][1 + 2 * kFaces];
  uint64_t hand[2][kHandKinds][3];
  uint64_t stm;
  Zobrist() {
    uint64_t x = 0x4B796F746F53686Full;  // "KyotoSho"
    auto next = [&x]() {
      uint64_t z = (x += 0x9E3779B97F4A7C15ull);
      z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
      z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
      return z ^ (z >> 31);
    };
    for (auto& sq : cell)
      for (auto& v : sq) v = next();
    for (auto& c : hand)
      for (auto& k : c)
        for (auto& v : k) v = next();
    stm = next();
  }
};
const Zobrist& zobrist() {
  static const Zobrist z;
  return z;
}

constexpr char kHandLetters[kHandKinds] = {'P', 'T', 'S', 'G'};  // 持ち駒の組を表す文字（表の面）

int parse_hand_kind(char c) {
  const char u = char(c >= 'a' && c <= 'z' ? c - 32 : c);
  const Face f = parse_face(u);
  if (f == KING) throw std::invalid_argument("king cannot be in hand");
  return hand_kind(f);
}

}  // namespace

std::string square_name(int sq) {
  return std::string{char('A' + col_of(sq)), char('1' + row_of(sq))};
}

int parse_square(std::string_view s) {
  if (s.size() != 2 || s[0] < 'A' || s[0] >= 'A' + kCols || s[1] < '1' || s[1] >= '1' + kRows)
    throw std::invalid_argument("bad square: " + std::string(s));
  return make_square(s[1] - '1', s[0] - 'A');
}

char face_letter(Face f) { return "PRTLSBGNK"[f]; }

Face parse_face(char c) {
  const char u = char(c >= 'a' && c <= 'z' ? c - 32 : c);
  for (int f = 0; f < kFaces; ++f)
    if (face_letter(Face(f)) == u) return Face(f);
  throw std::invalid_argument(std::string("bad piece letter: ") + c);
}

std::string Move::to_string() const {
  if (!is_valid()) return "none";
  if (is_drop()) return std::string{face_letter(drop_face()), '*'} + square_name(to());
  return square_name(from()) + square_name(to());
}

Move Move::parse(std::string_view s) {
  if (s.size() != 4) throw std::invalid_argument("bad move: " + std::string(s));
  if (s[1] == '*') {
    const Face f = parse_face(s[0]);
    if (f == KING) throw std::invalid_argument("bad move: " + std::string(s));
    return drop(f, parse_square(s.substr(2)));
  }
  return board(parse_square(s.substr(0, 2)), parse_square(s.substr(2)));
}

uint32_t attacks(Color c, Face f, int sq, uint32_t occ) {
  switch (f) {
    case ROOK: return slide_attacks(c, sq, occ, kRookDirs);
    case BISHOP: return slide_attacks(c, sq, occ, kBishopDirs);
    case LANCE: return slide_attacks(c, sq, occ, kLanceDirs);
    default: return steps().t[c][f][sq];
  }
}

Position Position::initial() { return from_string("pgkst/5/5/5/TSKGP b -"); }

void Position::recompute_derived() {
  occ_ = {0, 0};
  king_sq_ = {-1, -1};
  const Zobrist& z = zobrist();
  key_ = stm_ == GOTE ? z.stm : 0;
  for (int sq = 0; sq < kSquares; ++sq) {
    const Cell x = cell_[sq];
    key_ ^= z.cell[sq][x];
    if (x == kEmpty) continue;
    occ_[cell_color(x)] |= square_bit(sq);
    if (cell_face(x) == KING) king_sq_[cell_color(x)] = int8_t(sq);
  }
  for (int c = 0; c < 2; ++c)
    for (int k = 0; k < kHandKinds; ++k) key_ ^= z.hand[c][k][hand_[c][k]];
}

Position Position::from_string(std::string_view s) {
  Position p;
  const size_t sp1 = s.find(' ');
  const size_t sp2 = sp1 == std::string_view::npos ? sp1 : s.find(' ', sp1 + 1);
  if (sp2 == std::string_view::npos) throw std::invalid_argument("bad position: " + std::string(s));
  const std::string_view board = s.substr(0, sp1), stm = s.substr(sp1 + 1, sp2 - sp1 - 1), hand = s.substr(sp2 + 1);

  int r = 0, c = 0;
  int count[kHandKinds] = {}, kings[2] = {};
  for (char ch : board) {
    if (ch == '/') {
      if (c != kCols) throw std::invalid_argument("bad position (row width): " + std::string(s));
      ++r;
      c = 0;
    } else if (ch >= '1' && ch <= '5') {
      c += ch - '0';
    } else {
      if (r >= kRows || c >= kCols) throw std::invalid_argument("bad position (too many squares): " + std::string(s));
      const Face f = parse_face(ch);
      const Color col = (ch >= 'a' && ch <= 'z') ? GOTE : SENTE;
      p.cell_[make_square(r, c)] = make_cell(col, f);
      if (f == KING) ++kings[col];
      else ++count[hand_kind(f)];
      ++c;
    }
    if (c > kCols) throw std::invalid_argument("bad position (row width): " + std::string(s));
  }
  if (r != kRows - 1 || c != kCols) throw std::invalid_argument("bad position (rows): " + std::string(s));
  if (kings[SENTE] != 1 || kings[GOTE] != 1) throw std::invalid_argument("each side needs exactly one king");

  if (stm == "b") p.stm_ = SENTE;
  else if (stm == "w") p.stm_ = GOTE;
  else throw std::invalid_argument("bad side to move: " + std::string(stm));

  if (hand != "-") {
    for (char ch : hand) {
      const int k = parse_hand_kind(ch);
      const Color col = (ch >= 'a' && ch <= 'z') ? GOTE : SENTE;
      ++p.hand_[col][k];
      ++count[k];
    }
  }
  for (int k = 0; k < kHandKinds; ++k)
    if (count[k] > 2) throw std::invalid_argument("too many pieces of one kind");
  p.recompute_derived();
  return p;
}

std::string Position::to_string() const {
  std::string out;
  for (int r = 0; r < kRows; ++r) {
    if (r) out += '/';
    int empty = 0;
    for (int c = 0; c < kCols; ++c) {
      const Cell x = cell_[make_square(r, c)];
      if (x == kEmpty) {
        ++empty;
        continue;
      }
      if (empty) out += char('0' + empty);
      empty = 0;
      const char l = face_letter(cell_face(x));
      out += cell_color(x) == SENTE ? l : char(l + 32);
    }
    if (empty) out += char('0' + empty);
  }
  out += stm_ == SENTE ? " b " : " w ";
  std::string hand;
  for (Color col : {SENTE, GOTE})
    for (int k = 0; k < kHandKinds; ++k)
      for (int i = 0; i < hand_[col][k]; ++i) hand += col == SENTE ? kHandLetters[k] : char(kHandLetters[k] + 32);
  return out + (hand.empty() ? "-" : hand);
}

uint32_t Position::attacked_by(Color c) const {
  const uint32_t occ = occ_[0] | occ_[1];
  uint32_t b = 0;
  for (uint32_t bits = occ_[c]; bits; bits &= bits - 1) {
    const int sq = std::countr_zero(bits);
    b |= attacks(c, cell_face(cell_[sq]), sq, occ);
  }
  return b;
}

bool Position::is_attacked(int sq, Color by) const {
  const uint32_t occ = occ_[0] | occ_[1];
  for (uint32_t bits = occ_[by]; bits; bits &= bits - 1) {
    const int from = std::countr_zero(bits);
    if (attacks(by, cell_face(cell_[from]), from, occ) & square_bit(sq)) return true;
  }
  return false;
}

void Position::generate_pseudo(MoveList& out) const {
  const Color us = stm_;
  const uint32_t occ = occ_[0] | occ_[1];
  for (uint32_t bits = occ_[us]; bits; bits &= bits - 1) {
    const int from = std::countr_zero(bits);
    for (uint32_t t = attacks(us, cell_face(cell_[from]), from, occ) & ~occ_[us]; t; t &= t - 1)
      out.push(Move::board(from, std::countr_zero(t)));
  }
  const uint32_t empty = ~occ & kBoardMask;
  for (int k = 0; k < kHandKinds; ++k) {
    if (!hand_[us][k]) continue;
    for (Face f : {Face(2 * k), Face(2 * k + 1)})
      for (uint32_t t = empty; t; t &= t - 1) out.push(Move::drop(f, std::countr_zero(t)));
  }
}

void Position::generate_moves(MoveList& out) const {
  out.clear();
  if (king_sq_[stm_] < 0) return;
  MoveList pseudo;
  generate_pseudo(pseudo);
  const Color us = stm_;
  for (Move m : pseudo) {
    const Position c = after(m);
    if (!c.is_attacked(c.king_sq_[us], opposite(us))) out.push(m);
  }
}

MoveList Position::legal_moves() const {
  MoveList ml;
  generate_moves(ml);
  return ml;
}

bool Position::is_legal(Move m) const {
  if (!m.is_valid()) return false;
  MoveList ml;
  generate_moves(ml);
  for (Move x : ml)
    if (x == m) return true;
  return false;
}

Status Position::status() const {
  if (king_sq_[stm_] < 0) return win_for(opposite(stm_));
  MoveList ml;
  generate_moves(ml);
  return ml.empty() ? win_for(opposite(stm_)) : Status::ONGOING;
}

Position Position::after(Move m) const {
  Position p = *this;
  const Color us = stm_;
  if (m.is_drop()) {
    const Face f = m.drop_face();
    p.cell_[m.to()] = make_cell(us, f);
    --p.hand_[us][hand_kind(f)];
  } else {
    const Cell moving = cell_[m.from()];
    const Cell captured = cell_[m.to()];
    if (captured != kEmpty && cell_face(captured) != KING) ++p.hand_[us][hand_kind(cell_face(captured))];
    p.cell_[m.from()] = kEmpty;
    p.cell_[m.to()] = make_cell(us, flipped(cell_face(moving)));  // 動いた駒は必ず裏返る（玉はそのまま）
  }
  p.stm_ = opposite(us);
  p.recompute_derived();
  return p;
}

Position Position::rotated() const {
  Position p;
  for (int sq = 0; sq < kSquares; ++sq) {
    const Cell x = cell_[sq];
    p.cell_[kSquares - 1 - sq] = x == kEmpty ? kEmpty : make_cell(opposite(cell_color(x)), cell_face(x));
  }
  p.hand_ = {hand_[1], hand_[0]};
  p.stm_ = opposite(stm_);
  p.recompute_derived();
  return p;
}

uint64_t perft(const Position& pos, int depth) {
  if (depth == 0) return 1;
  MoveList ml;
  pos.generate_moves(ml);
  if (depth == 1) return uint64_t(ml.size());
  uint64_t n = 0;
  for (Move m : ml) n += perft(pos.after(m), depth - 1);
  return n;
}

}  // namespace kyoto
