#include "dobutsu/position.hpp"

#include <algorithm>
#include <stdexcept>
#include <vector>

namespace dobutsu {

namespace {

constexpr char kLetters[kPieceTypes] = {'C', 'G', 'E', 'L', 'H'};

struct Dir {
  int dr, dc;  // 先手から見た向き（dr = -1 が前）
};

std::vector<Dir> directions(PieceType t) {
  switch (t) {
    case CHICK: return {{-1, 0}};
    case GIRAFFE: return {{-1, 0}, {1, 0}, {0, -1}, {0, 1}};
    case ELEPHANT: return {{-1, -1}, {-1, 1}, {1, -1}, {1, 1}};
    case LION: return {{-1, -1}, {-1, 0}, {-1, 1}, {0, -1}, {0, 1}, {1, -1}, {1, 0}, {1, 1}};
    case HEN: return {{-1, -1}, {-1, 0}, {-1, 1}, {0, -1}, {0, 1}, {1, 0}};
  }
  return {};
}

struct AttackTable {
  uint16_t bits[2][kPieceTypes][kSquares]{};
  AttackTable() {
    for (int c = 0; c < 2; ++c) {
      for (int t = 0; t < kPieceTypes; ++t) {
        for (int sq = 0; sq < kSquares; ++sq) {
          uint16_t b = 0;
          for (Dir d : directions(PieceType(t))) {
            // 後手は盤を180度回した向きに動く
            int dr = c == SENTE ? d.dr : -d.dr;
            int dc = c == SENTE ? d.dc : -d.dc;
            int r = row_of(sq) + dr, cc = col_of(sq) + dc;
            if (r >= 0 && r < kRows && cc >= 0 && cc < kCols) b |= square_bit(make_square(r, cc));
          }
          bits[c][t][sq] = b;
        }
      }
    }
  }
};

const AttackTable& attack_table() {
  static const AttackTable table;
  return table;
}

// 持ち駒の組 (先手の枚数, 後手の枚数) を 0〜5 に詰める（各駒は全部で2枚なので合計2以下）
constexpr uint64_t hand_code(int s, int g) { return g == 0 ? s : (g == 1 ? 3 + s : 5); }

int letter_to_type(char ch) {
  char up = (ch >= 'a' && ch <= 'z') ? char(ch - 'a' + 'A') : ch;
  for (int t = 0; t < kPieceTypes; ++t)
    if (kLetters[t] == up) return t;
  return -1;
}

[[noreturn]] void bad(std::string_view what, std::string_view input) {
  throw std::invalid_argument(std::string(what) + ": \"" + std::string(input) + "\"");
}

}  // namespace

std::string square_name(int sq) {
  return std::string{char('A' + col_of(sq)), char('1' + row_of(sq))};
}

int parse_square(std::string_view s) {
  if (s.size() != 2) bad("invalid square", s);
  char c = s[0];
  if (c >= 'a' && c <= 'c') c = char(c - 'a' + 'A');
  if (c < 'A' || c > 'C' || s[1] < '1' || s[1] > '4') bad("invalid square", s);
  return make_square(s[1] - '1', c - 'A');
}

char piece_letter(PieceType t) { return kLetters[t]; }

std::string Move::to_string() const {
  if (!is_valid()) return "none";
  if (is_drop()) return std::string{kLetters[drop_type()], '*'} + square_name(to());
  return square_name(from()) + square_name(to());
}

Move Move::parse(std::string_view s) {
  if (s.size() != 4) bad("invalid move", s);
  if (s[1] == '*') {
    int t = letter_to_type(s[0]);
    if (t < 0 || t >= kHandTypes) bad("invalid drop piece", s);
    return Move::drop(PieceType(t), parse_square(s.substr(2, 2)));
  }
  int from = parse_square(s.substr(0, 2));
  int to = parse_square(s.substr(2, 2));
  if (from == to) bad("invalid move", s);
  return Move::board(from, to);
}

uint16_t attacks(Color c, PieceType t, int sq) { return attack_table().bits[c][t][sq]; }

Position Position::initial() { return from_string("gle/1c1/1C1/ELG b -"); }

Position Position::from_string(std::string_view s) {
  // 空白で3つに分ける
  std::vector<std::string_view> parts;
  size_t i = 0;
  while (i < s.size()) {
    while (i < s.size() && s[i] == ' ') ++i;
    size_t j = i;
    while (j < s.size() && s[j] != ' ') ++j;
    if (j > i) parts.push_back(s.substr(i, j - i));
    i = j;
  }
  if (parts.size() != 3) bad("position needs 3 fields (board side hands)", s);

  Position p;
  int row = 0, col = 0;
  for (char ch : parts[0]) {
    if (ch == '/') {
      if (col != kCols) bad("row width must be 3", s);
      ++row, col = 0;
      if (row >= kRows) bad("too many rows", s);
    } else if (ch >= '1' && ch <= '3') {
      col += ch - '0';
      if (col > kCols) bad("row width must be 3", s);
    } else {
      int t = letter_to_type(ch);
      if (t < 0 || col >= kCols) bad("invalid board", s);
      Color c = (ch >= 'A' && ch <= 'Z') ? SENTE : GOTE;
      p.cell_[make_square(row, col)] = make_cell(c, PieceType(t));
      ++col;
    }
  }
  if (row != kRows - 1 || col != kCols) bad("board must have 4 rows of 3", s);

  if (parts[1] == "b") p.stm_ = SENTE;
  else if (parts[1] == "w") p.stm_ = GOTE;
  else bad("side must be b or w", s);

  if (parts[2] != "-") {
    for (char ch : parts[2]) {
      int t = letter_to_type(ch);
      if (t < 0 || t >= kHandTypes) bad("invalid hand piece", s);
      Color c = (ch >= 'A' && ch <= 'Z') ? SENTE : GOTE;
      ++p.hand_[c][t];
    }
  }

  // 駒の枚数を確認（キリン・ゾウ・ヒヨコ(ニワトリ含む)は全部で2枚まで、ライオンは各1枚まで）
  int count[kPieceTypes] = {};
  int lions[2] = {};
  for (Cell x : p.cell_) {
    if (x == kEmpty) continue;
    PieceType t = cell_type(x);
    if (t == LION) ++lions[cell_color(x)];
    else ++count[t == HEN ? CHICK : t];
  }
  for (int c = 0; c < 2; ++c)
    for (int t = 0; t < kHandTypes; ++t) count[t] += p.hand_[c][t];
  for (int t = 0; t < kHandTypes; ++t)
    if (count[t] > 2) bad("too many pieces", s);
  if (lions[0] > 1 || lions[1] > 1) bad("too many lions", s);

  p.recompute_derived();
  return p;
}

std::string Position::to_string() const {
  std::string out;
  for (int r = 0; r < kRows; ++r) {
    if (r > 0) out += '/';
    int empty = 0;
    for (int c = 0; c < kCols; ++c) {
      Cell x = cell_[make_square(r, c)];
      if (x == kEmpty) {
        ++empty;
        continue;
      }
      if (empty) out += char('0' + empty), empty = 0;
      char ch = kLetters[cell_type(x)];
      out += cell_color(x) == SENTE ? ch : char(ch - 'A' + 'a');
    }
    if (empty) out += char('0' + empty);
  }
  out += stm_ == SENTE ? " b " : " w ";
  std::string hands;
  for (int c = 0; c < 2; ++c)
    for (int t = 0; t < kHandTypes; ++t)
      for (int k = 0; k < hand_[c][t]; ++k)
        hands += c == SENTE ? kLetters[t] : char(kLetters[t] - 'A' + 'a');
  out += hands.empty() ? "-" : hands;
  return out;
}

void Position::recompute_derived() {
  occ_ = {0, 0};
  lion_sq_ = {-1, -1};
  for (int sq = 0; sq < kSquares; ++sq) {
    Cell x = cell_[sq];
    if (x == kEmpty) continue;
    occ_[cell_color(x)] |= square_bit(sq);
    if (cell_type(x) == LION) lion_sq_[cell_color(x)] = int8_t(sq);
  }
}

uint16_t Position::attacked_by(Color c) const {
  uint16_t b = 0;
  uint16_t pieces = occ_[c];
  while (pieces) {
    const int sq = std::countr_zero(pieces);
    pieces &= pieces - 1;
    b |= attacks(c, cell_type(cell_[sq]), sq);
  }
  return b;
}

Status Position::status() const {
  const Color us = stm_, them = opposite(stm_);
  if (lion_sq_[us] < 0) return win_for(them);
  if (lion_sq_[them] < 0) return win_for(us);
  if (row_of(lion_sq_[us]) == goal_row(us)) return win_for(us);
  return Status::ONGOING;
}

void Position::generate_moves(MoveList& out) const {
  out.clear();
  if (status() != Status::ONGOING) return;
  const Color us = stm_;
  const uint16_t own = occ_[us];

  for (int sq = 0; sq < kSquares; ++sq) {
    Cell x = cell_[sq];
    if (x == kEmpty || cell_color(x) != us) continue;
    uint16_t targets = attacks(us, cell_type(x), sq) & ~own;
    while (targets) {
      int to = std::countr_zero(targets);
      targets &= targets - 1;
      out.push(Move::board(sq, to));
    }
  }

  const uint16_t empty = ~(occ_[0] | occ_[1]) & kBoardMask;
  for (int t = 0; t < kHandTypes; ++t) {
    if (hand_[us][t] == 0) continue;
    uint16_t targets = empty;
    while (targets) {
      int to = std::countr_zero(targets);
      targets &= targets - 1;
      out.push(Move::drop(PieceType(t), to));
    }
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
  return std::find(ml.begin(), ml.end(), m) != ml.end();
}

Position Position::after(Move m) const {
  Position p = *this;
  const Color us = stm_, them = opposite(stm_);
  const int to = m.to();

  if (m.is_drop()) {
    const PieceType t = m.drop_type();
    --p.hand_[us][t];
    p.cell_[to] = make_cell(us, t);  // 打ったヒヨコは成らない
    p.occ_[us] |= square_bit(to);
  } else {
    const int from = m.from();
    const Cell captured = cell_[to];
    if (captured != kEmpty) {
      const PieceType ct = cell_type(captured);
      p.occ_[them] &= ~square_bit(to);
      if (ct == LION) {
        p.lion_sq_[them] = -1;  // ライオンは持ち駒にならない（その時点で決着）
      } else {
        ++p.hand_[us][ct == HEN ? CHICK : ct];  // ニワトリは取るとヒヨコに戻る
      }
    }
    PieceType t = cell_type(cell_[from]);
    if (t == CHICK && row_of(to) == goal_row(us)) t = HEN;  // 成りは強制
    p.cell_[to] = make_cell(us, t);
    p.cell_[from] = kEmpty;
    p.occ_[us] = uint16_t((p.occ_[us] & ~square_bit(from)) | square_bit(to));
    if (t == LION) p.lion_sq_[us] = int8_t(to);
  }
  p.stm_ = them;
  return p;
}

uint64_t Position::key() const {
  uint64_t k = 0;
  for (int sq = 0; sq < kSquares; ++sq) k |= uint64_t(cell_[sq]) << (4 * sq);
  for (int t = 0; t < kHandTypes; ++t) k |= hand_code(hand_[0][t], hand_[1][t]) << (48 + 3 * t);
  k |= uint64_t(stm_) << 57;
  return k;
}

Position Position::from_key(uint64_t key) {
  // hand_code の逆: 0〜5 → (先手の枚数, 後手の枚数)
  static constexpr uint8_t kSente[6] = {0, 1, 2, 0, 1, 0};
  static constexpr uint8_t kGote[6] = {0, 0, 0, 1, 1, 2};
  Position p;
  for (int sq = 0; sq < kSquares; ++sq) p.cell_[sq] = Cell((key >> (4 * sq)) & 0xF);
  for (int t = 0; t < kHandTypes; ++t) {
    const int code = int((key >> (48 + 3 * t)) & 0x7);
    p.hand_[SENTE][t] = kSente[code];
    p.hand_[GOTE][t] = kGote[code];
  }
  p.stm_ = Color((key >> 57) & 1);
  p.recompute_derived();
  return p;
}

Position Position::from_parts(const std::array<Cell, kSquares>& cells,
                              const std::array<std::array<uint8_t, kHandTypes>, 2>& hands, Color stm) {
  Position p;
  p.cell_ = cells;
  p.hand_ = hands;
  p.stm_ = stm;
  p.recompute_derived();
  return p;
}

uint64_t Position::canonical_key() const {
  const Position p = stm_ == SENTE ? *this : rotated();
  return std::min(p.key(), p.mirrored().key());
}

Position Position::rotated() const {
  Position p;
  for (int sq = 0; sq < kSquares; ++sq) {
    Cell x = cell_[sq];
    p.cell_[kSquares - 1 - sq] = x == kEmpty ? kEmpty : make_cell(opposite(cell_color(x)), cell_type(x));
  }
  p.hand_[SENTE] = hand_[GOTE];
  p.hand_[GOTE] = hand_[SENTE];
  p.stm_ = opposite(stm_);
  p.recompute_derived();
  return p;
}

Position Position::mirrored() const {
  Position p = *this;
  for (int r = 0; r < kRows; ++r)
    for (int c = 0; c < kCols; ++c) p.cell_[make_square(r, c)] = cell_[make_square(r, kCols - 1 - c)];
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

}  // namespace dobutsu
