#!/bin/sh
# Builds the chip's RTL for the browser: Verilator turns sim/sys_top.v and src/ into C++, Emscripten turns
# that and tools/playground/rtl.cpp into one JavaScript file with the WebAssembly inside.
# Needs verilator and emscripten (em++).  usage: sh tools/playground/build_rtl.sh [output.js]
set -e
cd "$(dirname "$0")/../.."
OUT=${1:-/tmp/moirai_rtl.js}; W=${TMPDIR:-/tmp}/moirai_rtl_build; rm -rf "$W"; mkdir -p "$W"
VR=$(verilator --getenv VERILATOR_ROOT)
verilator --cc -O3 -Wno-fatal -Wno-lint --public-flat-rw -DMOIRAI_BEHAV_RAM --Mdir "$W" --top-module sys_top \
  sim/sys_top.v src/moirai_sys.v src/moirai_core.v src/moirai_tape.v src/moirai_ram.v > "$W/verilator.log" 2>&1
em++ -O2 -std=c++17 -include stdint.h -DVL_IGNORE_UNKNOWN_ARCH -I "$W" -I "$VR/include" -I "$VR/include/vltstd" -Wno-everything \
  "$W"/Vsys_top.cpp "$W"/Vsys_top__Syms.cpp "$W"/Vsys_top___024root__*.cpp "$VR/include/verilated.cpp" "$VR/include/verilated_threads.cpp" \
  tools/playground/rtl.cpp \
  -s MODULARIZE=1 -s EXPORT_NAME=MoiraiRTL -s SINGLE_FILE=1 -s ALLOW_MEMORY_GROWTH=1 -s ENVIRONMENT=web,worker,node \
  -s EXPORTED_FUNCTIONS='["_pg_reset","_pg_word","_pg_mem","_pg_spawn","_pg_host","_pg_step","_pg_late","_pg_over","_pg_lag","_pg_nev","_pg_ev","_pg_data"]' \
  -o "$OUT"
ls -la "$OUT"
