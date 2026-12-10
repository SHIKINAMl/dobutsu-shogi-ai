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
)
target_include_directories(dobutsu_core PUBLIC core/include)
set_target_properties(dobutsu_core PROPERTIES POSITION_INDEPENDENT_CODE ON)

# ---- テスト・ツール（Python パッケージのビルド時は作らない）----
option(DOBUTSU_BUILD_TESTS "Build C++ tests and tools" ON)
if(DOBUTSU_BUILD_TESTS)
  enable_testing()
  add_executable(core_tests core/tests/test_main.cpp)
  target_link_libraries(core_tests PRIVATE dobutsu_core)
  add_test(NAME core_tests COMMAND core_tests)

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
