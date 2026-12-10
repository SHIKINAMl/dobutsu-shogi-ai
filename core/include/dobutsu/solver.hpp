// 完全解析（全局面の列挙と後退解析）
//
// 1. 列挙: 開始局面から到達できる、決着していない局面をすべて集める。
//    「手番側から見た向き」にそろえ、左右反転も同一視して1つにまとめる（canonical_key）。
//    相手のライオンを取れる局面は「1手で勝ち」と決まっているので、その先は展開しない
//    （取らなかった場合の続きは、最善を尽くす対局には出てこない）。
// 2. 後退解析: 決着の直前の局面から、戻し手（1手前の局面を作る手）をたどって
//    「手番側の勝ち／負け」と「決着までの手数」を確定させていく。
//    最後まで確定しない局面は、どちらも勝ちに持ち込めない（ループする）局面。
//
// 千日手は手順に依存するので、この表には入らない（対局中に Game の履歴で判定する）。
#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "dobutsu/position.hpp"

namespace dobutsu {

struct PerfectValue {
  enum Outcome : uint8_t {
    UNKNOWN = 0,       // どちらも勝ちに持ち込めない（引き分け相当・ループ）
    WIN = 1,           // 手番側の勝ち
    LOSS = 2,          // 手番側の負け
    NOT_IN_TABLE = 3,  // 表にない（開始局面から到達できない局面）
  };
  Outcome outcome = UNKNOWN;
  int distance = 0;  // 決着までの手数（両者が最善を尽くした場合）。決着済みの局面は 0
};

// 指し手と、その手を指した側から見た結果
struct MoveValue {
  Move move;
  PerfectValue value;
};

struct SolveStats {
  uint64_t positions = 0;  // 列挙した局面数（同一視した後）
  uint64_t wins = 0;
  uint64_t losses = 0;
  uint64_t unknown = 0;
  int max_distance = 0;
  int enum_passes = 0;
  double enum_seconds = 0.0;
  double retro_seconds = 0.0;
  PerfectValue start_value;
};

class PerfectTable {
 public:
  PerfectTable() = default;
  static PerfectTable load(const std::string& path);
  void save(const std::string& path) const;

  size_t size() const { return keys_.size(); }
  PerfectValue probe(const Position& pos) const;
  std::vector<MoveValue> move_values(const Position& pos) const;

  // 表の各局面（keys_ と同じ順）の最善手の番号（Move::id、正規化した向きでの手）。合法手がなければ kNoBestMove。
  // 同じ良さの手が複数あるときは、生成順で最初の手。threads=0 なら CPU のコア数ぶん並列に計算する
  static constexpr uint8_t kNoBestMove = 255;
  // as_rank=true なら、手の番号の代わりに table_move_order() の並びでの順位（0 から）を返す。
  // 同じ良さの手が複数あるときは、その並びで最初の手
  std::vector<uint8_t> best_moves(int threads = 0, bool as_rank = false) const;
  const std::vector<uint64_t>& keys() const { return keys_; }

 private:
  friend PerfectTable solve(const Position&, int, SolveStats*, bool);
  std::vector<uint64_t> keys_;    // canonical_key の昇順
  std::vector<uint16_t> values_;  // 0: UNKNOWN, それ以外: (勝ちなら 0x8000) | 手数
};

// start から到達できる全局面を解く。table_log2: 作業用ハッシュ表の大きさ（2^table_log2 エントリ）
PerfectTable solve(const Position& start, int table_log2 = 29, SolveStats* stats = nullptr, bool verbose = false);

// 局面 p の1手前としてありうる局面（p の手番ではない側が指して p になった局面）。
// 決着済みの局面や、開始局面から到達できない局面も含む。重複することがある
std::vector<Position> unmoves(const Position& p);

}  // namespace dobutsu
