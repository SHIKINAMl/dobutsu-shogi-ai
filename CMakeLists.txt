cmake_minimum_required(VERSION 3.20)
project(dobutsu_ai LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

if(MSVC)
  # /utf-8: ソース中の日本語コメントを正しく読む
  add_compile_options(/utf-8 /W4 /permissive-)
else()
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# ---- コア（ルール・探索）----
add_library(dobutsu_core STATIC
  core/src/position.cpp
  core/src/game.cpp
  core/src/eval.cpp
  core/src/search.cpp
  core/src/solver.cpp
  # 京都将棋
  core/src/kyoto/position.cpp
  core/src/kyoto/game.cpp
  core/src/kyoto/eval.cpp
  core/src/kyoto/search.cpp
)
target_include_directories(dobutsu_core PUBLIC core/include)
set_target_properties(dobutsu_core PROPERTIES POSITION_INDEPENDENT_CODE ON)

# ---- テスト・ツール（Python パッケージのビルド時は作らない）----
if(EMSCRIPTEN)
  set(_tests_default OFF)
else()
  set(_tests_default ON)
endif()
option(DOBUTSU_BUILD_TESTS "Build C++ tests and tools" ${_tests_default})
if(DOBUTSU_BUILD_TESTS)
  enable_testing()
  add_executable(core_tests core/tests/test_main.cpp)
  target_link_libraries(core_tests PRIVATE dobutsu_core)
  add_test(NAME core_tests COMMAND core_tests)

  add_executable(kyoto_tests core/tests/test_kyoto.cpp)
  target_link_libraries(kyoto_tests PRIVATE dobutsu_core)
  add_test(NAME kyoto_tests COMMAND kyoto_tests)

  add_executable(dobutsu_perft core/tools/perft_main.cpp)
  target_link_libraries(dobutsu_perft PRIVATE dobutsu_core)

  add_executable(dobutsu_solve core/tools/solve_main.cpp)
  target_link_libraries(dobutsu_solve PRIVATE dobutsu_core)
endif()

# ---- Python モジュール（uv sync / pip install でビルドされる）----
if(SKBUILD)
  set(PYBIND11_FINDPYTHON ON)
  find_package(pybind11 CONFIG REQUIRED)
  pybind11_add_module(_core core/bindings/module.cpp)
  target_link_libraries(_core PRIVATE dobutsu_core)
  install(TARGETS _core LIBRARY DESTINATION dobutsu)
endif()

# ---- ブラウザ版（GitHub Pages）: Emscripten で WebAssembly にする ----
#   emcmake cmake -S . -B build-wasm && cmake --build build-wasm
#   → web/frontend/src/wasm/dobutsu.mjs（wasm を埋め込んだ1ファイル）
if(EMSCRIPTEN)
  add_executable(dobutsu_wasm core/wasm/wasm_api.cpp)
  target_link_libraries(dobutsu_wasm PRIVATE dobutsu_core)
  # 強化学習AIのネットの推論（core/include/rl/net.hpp）を WebAssembly の SIMD で速くする
  target_compile_options(dobutsu_wasm PRIVATE -msimd128)
  target_link_options(dobutsu_wasm PRIVATE
    -lembind -O3
    -sMODULARIZE=1 -sEXPORT_ES6=1 -sEXPORT_NAME=createDobutsu
    -sENVIRONMENT=web,worker -sSINGLE_FILE=1 -sALLOW_MEMORY_GROWTH=1)
  set_target_properties(dobutsu_wasm PROPERTIES
    OUTPUT_NAME dobutsu SUFFIX ".mjs"
    RUNTIME_OUTPUT_DIRECTORY ${CMAKE_SOURCE_DIR}/web/frontend/src/wasm)
endif()