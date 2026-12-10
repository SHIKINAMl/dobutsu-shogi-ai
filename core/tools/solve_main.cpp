// 完全解析ツール
//   dobutsu_solve [出力ファイル=data/perfect.bin] [ハッシュ表の大きさ log2=29] ["開始局面"]
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>

#include "dobutsu/solver.hpp"

namespace {
const char* outcome_name(dobutsu::PerfectValue::Outcome o) {
  switch (o) {
    case dobutsu::PerfectValue::WIN: return "WIN";
    case dobutsu::PerfectValue::LOSS: return "LOSS";
    case dobutsu::PerfectValue::UNKNOWN: return "UNKNOWN";
    default: return "NOT_IN_TABLE";
  }
}
}  // namespace

int main(int argc, char** argv) {
  using namespace dobutsu;
  try {
    const std::string out = argc > 1 ? argv[1] : "data/perfect.bin";
    const int log2 = argc > 2 ? std::atoi(argv[2]) : 29;
    const Position start = argc > 3 ? Position::from_string(argv[3]) : Position::initial();
    std::printf("solving from %s (hash table 2^%d)\n", start.to_string().c_str(), log2);
    std::fflush(stdout);

    SolveStats st;
    const PerfectTable table = solve(start, log2, &st, true);
    const auto parent = std::filesystem::path(out).parent_path();
    if (!parent.empty()) std::filesystem::create_directories(parent);
    table.save(out);

    auto u = [](uint64_t v) { return static_cast<unsigned long long>(v); };
    std::printf("\npositions : %llu\n", u(st.positions));
    std::printf("  win     : %llu\n  loss    : %llu\n  unknown : %llu\n", u(st.wins), u(st.losses), u(st.unknown));
    std::printf("max distance : %d plies\n", st.max_distance);
    std::printf("time : enumerate %.1fs (%d passes), retrograde %.1fs\n", st.enum_seconds, st.enum_passes,
                st.retro_seconds);
    std::printf("start position : %s in %d plies (side to move = %s)\n", outcome_name(st.start_value.outcome),
                st.start_value.distance, start.side_to_move() == SENTE ? "sente" : "gote");
    std::printf("saved %s (%.1f MB)\n", out.c_str(), double(std::filesystem::file_size(out)) / (1024 * 1024));
  } catch (const std::exception& e) {
    std::fprintf(stderr, "error: %s\n", e.what());
    return 1;
  }
  return 0;
}
