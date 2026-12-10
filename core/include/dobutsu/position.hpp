// 動物将棋のルール（盤面・合法手生成・勝敗判定）
//
// 座標: 列 A〜C（先手から見て左→右）, 行 1〜4（上→下）。
//       マス番号 sq = row * 3 + col（A1=0, B1=1, C1=2, A2=3, ... C4=11）。
//       先手は 4 段目側にいて 1 段目へ向かう。
#pragma once

#include <array>
#include <bit>
#include <cstdint>
#include <string>
#include <string_view>

namespace dobutsu {

inline constexpr int kRows = 4;
inline constexpr int kCols = 3;
inline constexpr int kSquares = kRows * kCols;  // 12
inline constexpr int kHandTypes = 3;            // ヒヨコ・キリン・ゾウ
// 強化学習用の手のID数: 移動元(盤12 + 持ち駒3) × 移動先12
inline constexpr int kNumActions = (kSquares + kHandTypes) * kSquares;  // 180
inline constexpr uint16_t kBoardMask = (1u << kSquares) - 1;

enum Color : uint8_t { SENTE = 0, GOTE = 1 };
constexpr Color opposite(Color c) { return Color(c ^ 1); }

// 持ち駒になる駒（CHICK, GIRAFFE, ELEPHANT）を 0〜2 に置き、持ち駒の添字と揃える
enum PieceType : uint8_t { CHICK = 0, GIRAFFE = 1, ELEPHANT = 2, LION = 3, HEN = 4 };
inline constexpr int kPieceTypes = 5;

// マスの中身: 0 = 空, 1 + 駒の種類 + 5 * 手番
using Cell = uint8_t;
inline constexpr Cell kEmpty = 0;
constexpr Cell make_cell(Color c, PieceType t) { return Cell(1 + t + kPieceTypes * c); }
constexpr Color cell_color(Cell x) { return Color((x - 1) / kPieceTypes); }
constexpr PieceType cell_type(Cell x) { return PieceType((x - 1) % kPieceTypes); }

constexpr int make_square(int row, int col) { return row * kCols + col; }
constexpr int row_of(int sq) { return sq / kCols; }
constexpr int col_of(int sq) { return sq % kCols; }
constexpr uint16_t square_bit(int sq) { return uint16_t(1u << sq); }

// ライオンがトライを狙う段（相手陣の最奥）。ヒヨコが成る段でもある
constexpr int goal_row(Color c) { return c == SENTE ? 0 : kRows - 1; }

std::string square_name(int sq);
int parse_square(std::string_view s);  // 不正なら std::invalid_argument
char piece_letter(PieceType t);         // 大文字 C G E L H

// 指し手。ID = 移動元 * 12 + 移動先（移動元 12〜14 は持ち駒を打つ手）
class Move {
 public:
  constexpr Move() : id_(kNone) {}
  static constexpr Move board(int from, int to) { return Move(uint16_t(from * kSquares + to)); }
  static constexpr Move drop(PieceType t, int to) {
    return Move(uint16_t((kSquares + t) * kSquares + to));
  }
  static constexpr Move from_id(int id) { return Move(uint16_t(id)); }

  constexpr int id() const { return id_; }
  constexpr int from() const { return id_ / kSquares; }
  constexpr int to() const { return id_ % kSquares; }
  constexpr bool is_drop() const { return from() >= kSquares; }
  constexpr PieceType drop_type() const { return PieceType(from() - kSquares); }
  constexpr bool is_valid() const { return id_ < kNumActions; }
  constexpr bool operator==(const Move&) const = default;

  // 表記: 盤上の手 "B3B2", 打つ手 "C*B2"
  std::string to_string() const;
  static Move parse(std::string_view s);  // 不正なら std::invalid_argument

 private:
  static constexpr uint16_t kNone = 0xFFFF;
  constexpr explicit Move(uint16_t id) : id_(id) {}
  uint16_t id_;
};

// 合法手の最大数は 50 程度。余裕をみて固定長にする（探索中に確保・解放しない）
class MoveList {
 public:
  static constexpr int kCapacity = 96;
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

enum class Status : uint8_t { ONGOING, SENTE_WIN, GOTE_WIN };
constexpr Status win_for(Color c) { return c == SENTE ? Status::SENTE_WIN : Status::GOTE_WIN; }

// 駒 t が手番 c のとき、マス sq から動けるマスのビット集合
uint16_t attacks(Color c, PieceType t, int sq);

class Position {
 public:
  Position() = default;
  static Position initial();
  // 局面の文字列: "gle/1c1/1C1/ELG b -"（盤 / 手番 / 持ち駒）。不正なら std::invalid_argument
  static Position from_string(std::string_view s);
  std::string to_string() const;
  // key() で詰めた値から局面を戻す
  static Position from_key(uint64_t key);
  // 盤・持ち駒・手番を直接指定して作る（枚数などの確認はしない。完全解析の戻し手用）
  static Position from_parts(const std::array<Cell, kSquares>& cells,
                             const std::array<std::array<uint8_t, kHandTypes>, 2>& hands, Color stm);

  Cell cell(int sq) const { return cell_[sq]; }
  int hand(Color c, PieceType t) const { return hand_[c][t]; }
  Color side_to_move() const { return stm_; }
  uint16_t occupancy(Color c) const { return occ_[c]; }
  int lion_square(Color c) const { return lion_sq_[c]; }  // 取られていたら -1
  // 手番 c の駒が利いている（次に動ける）マスのビット集合
  uint16_t attacked_by(Color c) const;

  // 勝敗は局面だけで決まる:
  //   ・手番側のライオンがいない → 相手の勝ち（キャッチ）
  //   ・手番側のライオンが相手陣の最奥にいる → 手番側の勝ち（トライ成功: 相手が取れなかった）
  // 千日手は手順に依存するので Game で判定する
  Status status() const;
  bool is_terminal() const { return status() != Status::ONGOING; }

  // 動物将棋には王手の概念がないので、ルール上動ける手はすべて合法手。
  // 決着がついた局面では合法手なし
  void generate_moves(MoveList& out) const;
  MoveList legal_moves() const;
  bool is_legal(Move m) const;

  // 合法手を指した後の局面（合法かどうかは確認しない）
  Position after(Move m) const;

  // 局面を 58bit に詰めた値（盤 4bit×12 + 持ち駒 3bit×3 + 手番 1bit）。同じ局面なら同じ値
  uint64_t key() const;
  // 手番側から見た向きにそろえ、左右反転とも比べて小さいほう。完全解析で使う
  uint64_t canonical_key() const;

  const std::array<Cell, kSquares>& cells() const { return cell_; }
  const std::array<std::array<uint8_t, kHandTypes>, 2>& hands() const { return hand_; }

  Position rotated() const;   // 盤を180度回して先手と後手を入れ替える
  Position mirrored() const;  // 左右反転

  bool operator==(const Position&) const = default;

 private:
  void recompute_derived();

  std::array<Cell, kSquares> cell_{};
  std::array<std::array<uint8_t, kHandTypes>, 2> hand_{};
  std::array<uint16_t, 2> occ_{};
  std::array<int8_t, 2> lion_sq_{-1, -1};
  Color stm_ = SENTE;
};

// 深さ depth までの末端局面の数（決着した局面からは先に進まない）
uint64_t perft(const Position& pos, int depth);

}  // namespace dobutsu
