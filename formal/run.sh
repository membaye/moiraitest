#!/bin/sh
# Runs every proof and prints one line for each.  Needs SymbiYosys (sby), Yosys and the Yices solver, for
# example from the OSS CAD Suite.  Usage: sh formal/run.sh     (exit status 0 only if all of them pass)
cd "$(dirname "$0")" || exit 1
fail=0
echo "| proof | what it shows | result | seconds |"
echo "|---|---|---|---|"
run() {  # file task description
  s=$(date +%s)
  r=$(sby -f "$1.sby" "$2" 2>&1 | sed -n 's/.*DONE (\([A-Z]*\).*/\1/p' | tail -1)
  [ "$r" = PASS ] || fail=1
  echo "| $1 $2 | $3 | ${r:-ERROR} | $(( $(date +%s) - s )) |"
}
run core order16 "the pick is the earliest ready thread, lowest id first; no thread is issued twice (16 threads)"
run core order12 "the same in the 12-thread build"
run core order9  "the same in the 9-thread build"
run core past    "an instruction with logical time t reads the pins as they were at t"
run core future  "a pin does at cycle t + latency what the strongest order for it says, whatever the order of issue"
run core late    "the late flag is raised exactly when an instruction could not keep the contract"
run core sync    "a delay that follows the line gives the time its definition gives; pins 24 and 26 are what the manual says"
run core cover   "the situations the four proofs speak about do occur"
run core synccov "so do delays that follow a line: the edge early, on time, late, and none"
run fifo prove   "a host FIFO returns the bytes pushed, in order, and nothing else"
run fifo cover   "a byte travels through a full FIFO"
exit $fail
