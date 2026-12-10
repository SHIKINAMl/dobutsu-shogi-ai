#include "dobutsu/solver.hpp"

#include "dobutsu/eval.hpp"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <thread>

namespace dobutsu {

namespace {

using Cells = std::array<Cell, kSquares>;
using Hands = std::array<std::array<uint8_t, kHandTypes>, 2>;

constexpr uint64_t kKeyMask = (uint64_t(1) << 58) - 1;
constexpr uint64_t kExpandedBit = uint64_t(1) << 63;
constexpr uint16_t kWinBit = 0x8000;
constexpr uint16_t kDistMask = 0x7FFF;
constexpr char kMagic[8] = {'D', 'B', 'T', 'P', 'E', 'R', 'F', '1'};

double seconds_since(std::chrono::steady_clock::time_point t0) {
  return std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
}

// ---- 局面キー（Position::key / canonical_key と同じ詰め方を、配列から直接計算する）----

constexpr uint64_t hand_code(int s, int g) { return g == 0 ? s : (g == 1 ? 3 + s : 5); }

uint64_t pack(const Cells& c, const Hands& h, Color stm) {
  uint64_t k = 0;
  for (int sq = 0; sq < kSquares; ++sq) k |= uint64_t(c[sq]) << (4 * sq);
  for (int t = 0; t < kHandTypes; ++t) k |= hand_code(h[0][t], h[1][t]) << (48 + 3 * t);
  return k | (uint64_t(stm) << 57);
}

uint64_t canonical_key_of(Cells c, Hands h, Color stm) {
  if (stm == GOTE) {
    Cells r{};
    for (int sq = 0; sq < kSquares; ++sq) {
      const Cell x = c[sq];
      r[kSquares - 1 - sq] = x == kEmpty ? kEmpty : make_cell(opposite(cell_color(x)), cell_type(x));
    }
    c = r;
    std::swap(h[0], h[1]);
  }
  Cells m{};
  for (int r = 0; r < kRows; ++r)
    for (int col = 0; col < kCols; ++col) m[make_square(r, col)] = c[make_square(r, kCols - 1 - col)];
  return std::min(pack(c, h, SENTE), pack(m, h, SENTE));
}

// ---- 戻し手 ----
// p の手番ではない側 Y が最後に指した手を戻した局面（手番 Y）を、配列のまま emit に渡す
template <class F>
void for_each_unmove(const Position& p, F&& emit) {
  const Color X = p.side_to_move(), Y = opposite(X);
  Cells cells = p.cells();
  Hands hands = p.hands();
  for (int t = 0; t < kSquares; ++t) {
    const Cell x = cells[t];
    if (x == kEmpty || cell_color(x) != Y) continue;
    const PieceType T = cell_type(x);

    // (1) 打った手を戻す: 盤の駒を持ち駒に戻す（ニワトリとライオンは打てない）
    if (T == CHICK || T == GIRAFFE || T == ELEPHANT) {
      cells[t] = kEmpty;
      ++hands[Y][T];
      emit(cells, hands, Y);
      --hands[Y][T];
      cells[t] = x;
    }

    // (2) 盤上の手を戻す。動く前の駒の種類 O:
    //     ・ふつうは同じ種類。ただし最奥にいるヒヨコは打った駒なので、動いてきた可能性はない
    //     ・最奥にいるニワトリは、ヒヨコが成った可能性もある
    const bool on_goal = row_of(t) == goal_row(Y);
    PieceType origins[2];
    int n = 0;
    if (!(T == CHICK && on_goal)) origins[n++] = T;
    if (T == HEN && on_goal) origins[n++] = CHICK;

    for (int oi = 0; oi < n; ++oi) {
      const PieceType O = origins[oi];
      for (int f = 0; f < kSquares; ++f) {
        if (cells[f] != kEmpty || !(attacks(Y, O, f) & square_bit(t))) continue;
        cells[f] = make_cell(Y, O);
        // 取らずに動いた
        cells[t] = kEmpty;
        emit(cells, hands, Y);
        // 相手の駒を取って動いた: Y の持ち駒を1枚、相手の駒として t に戻す（ライオンは取ったら終局なので戻さない）
        for (int k = 0; k < kHandTypes; ++k) {
          if (hands[Y][k] == 0) continue;
          --hands[Y][k];
          cells[t] = make_cell(X, PieceType(k));
          emit(cells, hands, Y);
          if (k == CHICK) {  // 取ったのがニワトリだった可能性
            cells[t] = make_cell(X, HEN);
            emit(cells, hands, Y);
          }
          ++hands[Y][k];
        }
        cells[t] = x;
        cells[f] = kEmpty;
      }
    }
  }
}

// ---- 作業用ハッシュ表（開番地法）----
class KeyTable {
 public:
  explicit KeyTable(int log2)
      : slots_(size_t(1) << log2, 0), mask_((size_t(1) << log2) - 1), shift_(64 - log2) {}

  size_t capacity() const { return slots_.size(); }
  uint64_t count() const { return count_; }
  uint64_t& slot(size_t i) { return slots_[i]; }
  uint64_t slot(size_t i) const { return slots_[i]; }

  // 戻り値: 新しく入れたら true
  bool insert(uint64_t key) {
    size_t i = index(key);
    for (;;) {
      const uint64_t s = slots_[i];
      if (s == 0) {
        slots_[i] = key;
        if (++count_ * 10 > capacity() * 8)
          throw std::runtime_error("hash table is too full: increase table_log2");
        return true;
      }
      if ((s & kKeyMask) == key) return false;
      i = (i + 1) & mask_;
    }
  }

  int64_t find(uint64_t key) const {
    size_t i = index(key);
    for (;;) {
      const uint64_t s = slots_[i];
      if (s == 0) return -1;
      if ((s & kKeyMask) == key) return int64_t(i);
      i = (i + 1) & mask_;
    }
  }

 private:
  size_t index(uint64_t key) const { return size_t((key * 0x9E3779B97F4A7C15ull) >> shift_); }
  std::vector<uint64_t> slots_;  // 0 は空き（決着していない局面のキーは 0 にならない）
  size_t mask_;
  int shift_;
  uint64_t count_ = 0;
};

PerfectValue decode(uint16_t v) {
  if (v == 0) return {PerfectValue::UNKNOWN, 0};
  return {(v & kWinBit) ? PerfectValue::WIN : PerfectValue::LOSS, int(v & kDistMask)};
}

}  // namespace

std::vector<Position> unmoves(const Position& p) {
  std::vector<Position> out;
  for_each_unmove(p, [&](const Cells& c, const Hands& h, Color stm) { out.push_back(Position::from_parts(c, h, stm)); });
  return out;
}

PerfectTable solve(const Position& start, int table_log2, SolveStats* stats_out, bool verbose) {
  SolveStats st;
  PerfectTable result;
  if (start.is_terminal()) {
    if (stats_out) *stats_out = st;
    return result;
  }
  KeyTable table(table_log2);
  const size_t cap = table.capacity();

  // ---------- 1. 列挙 ----------
  auto t0 = std::chrono::steady_clock::now();
  table.insert(start.canonical_key());
  for (bool any = true; any;) {
    any = false;
    ++st.enum_passes;
    for (size_t i = 0; i < cap; ++i) {
      const uint64_t s = table.slot(i);
      if (s == 0 || (s & kExpandedBit)) continue;
      table.slot(i) = s | kExpandedBit;
      any = true;
      const Position p = Position::from_key(s & kKeyMask);
      // 相手のライオンを取れる局面は「1手で勝ち」と決まっているので、その先（取らなかった場合）は展開しない
      if (p.attacked_by(p.side_to_move()) & square_bit(p.lion_square(opposite(p.side_to_move())))) continue;
      MoveList ml;
      p.generate_moves(ml);
      for (Move m : ml) {
        const Position c = p.after(m);
        if (!c.is_terminal()) table.insert(c.canonical_key());
      }
    }
    if (verbose) {
      std::printf("  enumerate pass %d: %llu positions (%.1fs)\n", st.enum_passes,
                  static_cast<unsigned long long>(table.count()), seconds_since(t0));
      std::fflush(stdout);
    }
  }
  st.positions = table.count();
  st.enum_seconds = seconds_since(t0);

  // ---------- 2. 後退解析 ----------
  t0 = std::chrono::steady_clock::now();
  std::vector<uint16_t> values(cap, 0);
  std::vector<uint8_t> counters(cap, 0);  // 結果が決まっていない子局面の数

  // 初期化: 1手で決着する局面を確定させ、残りは「子局面（同一視した後）の数」を数える
  uint64_t decided = 0;
  for (size_t i = 0; i < cap; ++i) {
    const uint64_t s = table.slot(i);
    if (s == 0) continue;
    const Position p = Position::from_key(s & kKeyMask);
    MoveList ml;
    p.generate_moves(ml);
    uint64_t children[MoveList::kCapacity];
    int n = 0;
    bool win_now = false;
    for (Move m : ml) {
      const Position c = p.after(m);
      if (c.is_terminal()) {
        if (c.status() == win_for(p.side_to_move())) win_now = true;  // ライオンを取って勝ち
        continue;  // そうでなければ、指した瞬間に負けが決まる手（相手のトライを止められない）
      }
      const uint64_t k = c.canonical_key();
      if (std::find(children, children + n, k) == children + n) children[n++] = k;
    }
    if (win_now) {
      values[i] = kWinBit | 1;
      ++decided;
    } else if (n == 0) {
      values[i] = 1;  // どの手を指しても、すぐ負ける
      ++decided;
    } else {
      counters[i] = uint8_t(n);
    }
  }
  if (decided) st.max_distance = 1;
  if (verbose) {
    std::printf("  distance 1: %llu decided (%.1fs)\n", static_cast<unsigned long long>(decided), seconds_since(t0));
    std::fflush(stdout);
  }

  // 手数 d で確定した局面から1手戻った局面を、手数 d+1 で確定させていく
  std::vector<uint64_t> preds;
  for (int d = 1;; ++d) {
    bool found = false;
    uint64_t newly = 0;
    for (size_t i = 0; i < cap; ++i) {
      const uint16_t v = values[i];
      if (v == 0 || (v & kDistMask) != d) continue;
      found = true;
      const bool child_wins = (v & kWinBit) != 0;  // 確定した局面で、その手番側が勝つか
      const Position p = Position::from_key(table.slot(i) & kKeyMask);
      preds.clear();
      for_each_unmove(p, [&](const Cells& c, const Hands& h, Color stm) {
        const uint64_t k = canonical_key_of(c, h, stm);
        if (std::find(preds.begin(), preds.end(), k) == preds.end()) preds.push_back(k);
      });
      for (uint64_t k : preds) {
        const int64_t j = table.find(k);
        if (j < 0 || values[j] != 0) continue;
        if (!child_wins) {
          // 相手を負けの局面にできる → 勝ち（手数の小さい順に処理しているので、最短の勝ち）
          values[j] = uint16_t(kWinBit | (d + 1));
          ++newly;
        } else if (--counters[j] == 0) {
          // どの手を指しても相手の勝ちになる → 負け（最後に確定した子がいちばん長く粘れる手）
          values[j] = uint16_t(d + 1);
          ++newly;
        }
      }
    }
    if (!found) break;
    decided += newly;
    if (newly) st.max_distance = d + 1;
    if (verbose && newly) {
      std::printf("  distance %d: %llu decided (total %llu, %.1fs)\n", d + 1, static_cast<unsigned long long>(newly),
                  static_cast<unsigned long long>(decided), seconds_since(t0));
      std::fflush(stdout);
    }
  }
  st.retro_seconds = seconds_since(t0);
  counters.clear();
  counters.shrink_to_fit();

  // ---------- 3. 表にまとめる（キーの昇順）----------
  result.keys_.reserve(st.positions);
  for (size_t i = 0; i < cap; ++i)
    if (table.slot(i)) result.keys_.push_back(table.slot(i) & kKeyMask);
  std::sort(result.keys_.begin(), result.keys_.end());
  result.values_.resize(result.keys_.size());
  for (size_t i = 0; i < result.keys_.size(); ++i) {
    const uint16_t v = values[size_t(table.find(result.keys_[i]))];
    result.values_[i] = v;
    if (v == 0) ++st.unknown;
    else if (v & kWinBit) ++st.wins;
    else ++st.losses;
  }
  st.start_value = result.probe(start);
  if (stats_out) *stats_out = st;
  return result;
}

PerfectValue PerfectTable::probe(const Position& pos) const {
  const Status s = pos.status();
  if (s != Status::ONGOING)
    return {s == win_for(pos.side_to_move()) ? PerfectValue::WIN : PerfectValue::LOSS, 0};
  const uint64_t k = pos.canonical_key();
  const auto it = std::lower_bound(keys_.begin(), keys_.end(), k);
  if (it == keys_.end() || *it != k) return {PerfectValue::NOT_IN_TABLE, 0};
  return decode(values_[size_t(it - keys_.begin())]);
}

std::vector<MoveValue> PerfectTable::move_values(const Position& pos) const {
  std::vector<MoveValue> out;
  MoveList ml;
  pos.generate_moves(ml);
  for (Move m : ml) {
    const PerfectValue c = probe(pos.after(m));
    PerfectValue v = c;
    if (c.outcome == PerfectValue::WIN) v = {PerfectValue::LOSS, c.distance + 1};
    else if (c.outcome == PerfectValue::LOSS) v = {PerfectValue::WIN, c.distance + 1};
    out.push_back({m, v});
  }
  return out;
}

std::vector<uint8_t> PerfectTable::best_moves(int threads, bool as_rank) const {
  // 手の良さ: 勝ちは早いほど、負けは遅いほど良い（Python の perfect.rank_key と同じ順）
  auto rank = [](const PerfectValue& v) {
    switch (v.outcome) {
      case PerfectValue::WIN: return 3000 - v.distance;
      case PerfectValue::LOSS: return 1000 + v.distance;
      default: return 2000;  // UNKNOWN / NOT_IN_TABLE
    }
  };
  std::vector<uint8_t> out(keys_.size(), kNoBestMove);
  const size_t n = keys_.size();
  if (threads <= 0) threads = int(std::max(1u, std::thread::hardware_concurrency()));
  auto work = [&](size_t lo, size_t hi) {
    for (size_t i = lo; i < hi; ++i) {
      const Position p = Position::from_key(keys_[i]);
      int best = -1;
      if (as_rank) {
        const std::vector<Move> order = table_move_order(p);
        for (size_t j = 0; j < order.size(); ++j) {
          const Position c = p.after(order[j]);
          PerfectValue v = probe(c);
          if (v.outcome == PerfectValue::WIN) v = {PerfectValue::LOSS, v.distance + 1};
          else if (v.outcome == PerfectValue::LOSS) v = {PerfectValue::WIN, v.distance + 1};
          const int r = rank(v);
          if (r > best) {
            best = r;
            out[i] = uint8_t(j);
          }
        }
        continue;
      }
      for (const MoveValue& mv : move_values(p)) {
        const int r = rank(mv.value);
        if (r > best) {
          best = r;
          out[i] = uint8_t(mv.move.id());
        }
      }
    }
  };
  std::vector<std::thread> pool;
  const size_t chunk = (n + size_t(threads) - 1) / size_t(threads);
  for (int t = 0; t < threads; ++t) {
    const size_t lo = std::min(n, size_t(t) * chunk), hi = std::min(n, lo + chunk);
    if (lo < hi) pool.emplace_back(work, lo, hi);
  }
  for (auto& th : pool) th.join();
  return out;
}

// パスは UTF-8 の文字列として受け取る（Windows で日本語を含むパスを開けるようにするため）
static std::filesystem::path utf8_path(const std::string& s) {
  return std::filesystem::path(std::u8string(s.begin(), s.end()));
}

void PerfectTable::save(const std::string& path) const {
  std::ofstream f(utf8_path(path), std::ios::binary);
  if (!f) throw std::runtime_error("cannot open for writing: " + path);
  const uint64_t n = keys_.size();
  f.write(kMagic, sizeof(kMagic));
  f.write(reinterpret_cast<const char*>(&n), sizeof(n));
  f.write(reinterpret_cast<const char*>(keys_.data()), std::streamsize(n * sizeof(uint64_t)));
  f.write(reinterpret_cast<const char*>(values_.data()), std::streamsize(n * sizeof(uint16_t)));
  if (!f) throw std::runtime_error("failed to write: " + path);
}

PerfectTable PerfectTable::load(const std::string& path) {
  std::ifstream f(utf8_path(path), std::ios::binary);
  if (!f) throw std::runtime_error("cannot open: " + path);
  char magic[8];
  uint64_t n = 0;
  f.read(magic, sizeof(magic));
  f.read(reinterpret_cast<char*>(&n), sizeof(n));
  if (!f || std::memcmp(magic, kMagic, sizeof(kMagic)) != 0) throw std::runtime_error("not a perfect table: " + path);
  PerfectTable t;
  t.keys_.resize(n);
  t.values_.resize(n);
  f.read(reinterpret_cast<char*>(t.keys_.data()), std::streamsize(n * sizeof(uint64_t)));
  f.read(reinterpret_cast<char*>(t.values_.data()), std::streamsize(n * sizeof(uint16_t)));
  if (!f) throw std::runtime_error("truncated perfect table: " + path);
  return t;
}

}  // namespace dobutsu
