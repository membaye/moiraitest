#!/bin/sh
# How much of the kernel and the trace memory do lockstep's random programs reach?
#   sh sim/coverage.sh [programs] [seed]        (needs verilator; a few minutes for 3000 programs)
# Builds the lockstep simulation with Verilator's counters on (every line, every branch, every bit of every
# signal both ways), runs lockstep on it and prints tools/coverage.py's account.  Fails if lockstep fails, or if
# a line or branch is left unreached that is not on the list in tools/coverage.py with its reason.
cd "$(dirname "$0")" || exit 1
verilator --cc --exe --build --coverage -O3 -CFLAGS -O1 -Wno-fatal -Wno-lint --public-flat-rw \
  -DMOIRAI_BEHAV_RAM ${MOIRAI_NT:+-DMOIRAI_NT=$MOIRAI_NT} --Mdir obj_cov --top-module sys_top -o sys_tb \
  sys_top.v ../src/moirai_sys.v ../src/moirai_core.v ../src/moirai_tape.v ../src/moirai_ram.v sys_tb.cpp > obj_cov.log 2>&1 || { tail -20 obj_cov.log; exit 1; }
MOIRAI_SIM="$PWD/obj_cov/sys_tb" MOIRAI_COV="$PWD/obj_cov/coverage.dat" python3 ../tools/lockstep.py "${1:-3000}" "${2:-cov}" > obj_cov/lockstep.log 2>&1 || { tail -5 obj_cov/lockstep.log; exit 1; }
python3 ../tools/coverage.py obj_cov/coverage.dat --check
