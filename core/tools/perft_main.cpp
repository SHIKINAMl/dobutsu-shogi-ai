// perft の計測ツール
//   dobutsu_perft [最大深さ] ["局面の文字列"]
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <exception>

#include "dobutsu/position.hpp"

int main(int argc, char** argv) {
  using namespace dobutsu;
  try {
    const int max_depth = argc > 1 ? std::atoi(argv[1]) : 9;
    const Position pos = argc > 2 ? Position::from_string(argv[2]) : Position::initial();
    std::printf("position: %s\n", pos.to_string().c_str());
    for (int d = 1; d <= max_depth; ++d) {
      const auto t0 = std::chrono::steady_clock::now();
      const uint64_t n = perft(pos, d);
      const double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
      std::printf("depth %2d: %15llu  %8.3fs  %8.1f Mnodes/s\n", d, static_cast<unsigned long long>(n), sec,
                  sec > 0 ? n / sec / 1e6 : 0.0);
    }
  } catch (const std::exception& e) {
    std::fprintf(stderr, "error: %s\n", e.what());
    return 1;
  }
  return 0;
}
