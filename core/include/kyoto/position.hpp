// 京都将棋のルール（盤面・合法手生成・勝敗判定）
//
// 5×5の盤で、玉と4組の駒（と/香・銀/角・金/桂・歩/飛）を使う。玉以外の駒は、動くたびに必ず裏返る。
// 取った駒は、どちらの面でも打てる（二歩・打ち歩詰め・行き所のない駒の禁止はない）。
//
// 座標: 列 A〜E（先手から見て左→右）, 行 1〜5（上→下）。
//       マス番号 sq = row * 5 + col（A1=0, B1=1, ... E5=24）。先手は 5 段目側にいて 1 段目へ向かう。
// 手番・勝敗の型は動物将棋と共通（dobutsu::Color, dobutsu::Status）。
#pragma once

#include <array>
#include <cstdint>
#include <string>
#include <string_view>

#include "dobutsu/position.hpp"

namespace kyoto {

using dobutsu::Color;
using dobutsu::GOTE;
using dobutsu::opposite;
using dobutsu::SENTE;
using dobutsu::Status;
using dobutsu::win_for;

inline constexpr int kRows = 5;
inline constexpr int kCols = 5;
inline constexpr int kSquares = kRows * kCols;  // 25
inline constexpr uint32_t kBoardMask = (1u << kSquares) - 1;

// 駒の面。表と裏が隣どうし（face ^ 1 が裏返した面）。face >> 1 が持ち駒の種類（組）
enum Face : uint8_t {
  PAWN = 0, ROOK = 1,     // 歩 / 飛
  TOKIN = 2, LANCE = 3,   // と / 香
  SILVER = 4, BISHOP = 5, // 銀 / 角
  GOLD = 6, KNIGHT = 7,   // 金 / 桂
  KING = 8,               // 玉（裏返らない）
};
inline constexpr int kFaces = 9;
inline constexpr int kDropFaces = 8;  // 打てる面（玉以外）
inline constexpr int kHandKinds = 4;  // 持ち駒の種類: 歩飛・と香・銀角・金桂

constexpr Face flipped(Face f) { return f == KING ? KING : Face(f ^ 1); }
constexpr int hand_kind(Face f) { return f >> 1; }

// 強化学習用の手のID数: 移動元(盤25 + 打つ面8) × 移動先25
inline constexpr int kNumActions = (kSquares + kDropFaces) * kSquares;  // 825

// マスの中身: 0 = 空, 1 + 面 + 9 * 手番
using Cell = uint8_t;
inline constexpr Cell kEmpty = 0;
constexpr Cell make_cell(Color c, Face f) { return Cell(1 + f + kFaces * c); }
constexpr Color cell_color(Cell x) { return Color((x - 1) / kFaces); }
constexpr Face cell_face(Cell x) { return Face((x - 1) % kFaces); }

constexpr int make_square(int row, int col) { return row * kCols + col; }
constexpr int row_of(int sq) { return sq / kCols; }
constexpr int col_of(int sq) { return sq % kCols; }
constexpr uint32_t square_bit(int sq) { return 1u << sq; }

std::string square_name(int sq);
int parse_square(std::string_view s);  // 不正なら std::invalid_argument
char face_letter(Face f);              // 大文字 P R T L S B G N K
Face parse_face(char c);               // 大文字・小文字どちらでも。不正なら std::invalid_argument

// 指し手。ID = 移動元 * 25 + 移動先（移動元 25〜32 は、面 0〜7 で持ち駒を打つ手）
// 表記: 盤上の手 "C5C4"（裏返りは必ず起きるので書かない）、打つ手 "R*C3"（打つ面の文字）
class Move {
 public:
  constexpr Move() : id_(kNone) {}
  static constexpr Move board(int from, int to) { return Move(uint16_t(from * kSquares + to)); }
  static constexpr Move drop(Face f, int to) { return Move(uint16_t((kSquares + f) * kSquares + to)); }
  static constexpr Move from_id(int id) { return Move(uint16_t(id)); }

  constexpr int id() const { return id_; }
  constexpr int from() const { return id_ / kSquares; }
  constexpr int to() const { return id_ % kSquares; }
  constexpr bool is_drop() const { return from() >= kSquares; }
  constexpr Face drop_face() const { return Face(from() - kSquares); }
  constexpr bool is_valid() const { return id_ < kNumActions; }
  constexpr bool operator==(const Move&) const = default;

  std::string to_string() const;
  static Move parse(std::string_view s);  // 不正なら std::invalid_argument

 private:
  static constexpr uint16_t kNone = 0xFFFF;
  constexpr explicit Move(uint16_t id) : id_(id) {}
  uint16_t id_;
};

// 合法手の最大数。持ち駒4種×2面×空きマス23 + 盤上の手でも 300 を超えない
class MoveList {
 public:
  static constexpr int kCapacity = 320;
  void clear() { size_ = 0; }
  void push(Move m) { moves_[size_++] = m; }
  int size() const { return size_; }
  bool empty() const { return size_ == 0; }
  Move operator[](int i) const { return moves_[i]; }
  Move& operator[](int i) { return moves_[i]; }
  const Move* begin() const { return moves_.data(); }
  const Move* end() const { return moves_.data() + size_; }

 private:
  std::array<Move, kCapacity> moves_{};
  int size_ = 0;
};

// 面 f の駒が手番 c のとき、マス sq から動ける（利いている）マスのビット集合。occ は盤上の全駒（飛び駒が止まる）
uint32_t attacks(Color c, Face f, int sq, uint32_t occ);

class Position {
 public:
  Position() = default;
  static Position initial();
  // 局面の文字列: "pgkst/5/5/5/TSKGP b -"（盤 / 手番 / 持ち駒）。
  // 盤の文字は面（大文字が先手）。持ち駒は組の文字 P T S G（大文字が先手）。不正なら std::invalid_argument
  static Position from_string(std::string_view s);
  std::string to_string() const;

  Cell cell(int sq) const { return cell_[sq]; }
  int hand(Color c, int kind) const { return hand_[c][kind]; }
  Color side_to_move() const { return stm_; }
  uint32_t occupancy(Color c) const { return occ_[c]; }
  int king_square(Color c) const { return king_sq_[c]; }

  // 手番 c の駒が利いているマスのビット集合
  uint32_t attacked_by(Color c) const;
  bool is_attacked(int sq, Color by) const;
  bool in_check() const { return king_sq_[stm_] >= 0 && is_attacked(king_sq_[stm_], opposite(stm_)); }

  // 自玉に王手がかかったままになる手を除いた、すべての手
  void generate_moves(MoveList& out) const;
  MoveList legal_moves() const;
  bool is_legal(Move m) const;
  // 合法手がなければ（詰み）手番側の負け。千日手は手順に依存するので Game で判定する
  Status status() const;
  bool is_terminal() const { return status() != Status::ONGOING; }

  // 指した後の局面（合法かどうかは確認しない）
  Position after(Move m) const;

  // 局面のハッシュ値（Zobrist）。同じ局面なら同じ値。千日手の判定と置換表に使う
  uint64_t key() const { return key_; }

  Position rotated() const;  // 盤を180度回して先手と後手を入れ替える

  bool operator==(const Position& o) const {
    return cell_ == o.cell_ && hand_ == o.hand_ && stm_ == o.stm_;
  }

 private:
  void generate_pseudo(MoveList& out) const;
  void recompute_derived();

  std::array<Cell, kSquares> cell_{};
  std::array<std::array<uint8_t, kHandKinds>, 2> hand_{};
  std::array<uint32_t, 2> occ_{};
  std::array<int8_t, 2> king_sq_{-1, -1};
  Color stm_ = SENTE;
  uint64_t key_ = 0;
};

// 深さ depth までの末端局面の数（詰んだ局面からは先に進まない）
uint64_t perft(const Position& pos, int depth);

}  // namespace kyoto
