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
run core order14 "the same in the 14-thread build, the one that is laid out"
run core order12 "the same in the 12-thread build"
run core order9  "the same in the 9-thread build"
run core past    "an instruction with logical time t reads the pins as they were at t"
run core future  "a pin does at cycle t + latency what the strongest order for it says, whatever the order of issue"
run core late    "the late flag is raised exactly when an instruction could not keep the contract"
run core sync    "a delay that follows the line gives the time its definition gives; pins 24 and 26 are what the manual says"
run core isa_pin   "does what docs/ISA.md says, for every word and every state: pin: the levels ordered for one or two pins"
run core isa_out   "does what docs/ISA.md says, for every word and every state: out: the bit, inversion, NRZI, the pair, the shift, CRC and run monitor"
run core isa_in    "does what docs/ISA.md says, for every word and every state: in: the same for a bit read from a pin"
run core isa_br    "does what docs/ISA.md says, for every word and every state: the sixteen branches, djnz, call and jr"
run core isa_alu   "does what docs/ISA.md says, for every word and every state: arithmetic, shifts, since, swap, the CRC halves, and the four tests"
run core isa_ldi   "does what docs/ISA.md says, for every word and every state: ldi"
run core isa_spin  "does what docs/ISA.md says, for every word and every state: spin: the flag says whether a thread was free"
run core isa_cut   "does what docs/ISA.md says, for every word and every state: cut and usurp: where the thread goes on"
run core isa_fifo  "does what docs/ISA.md says, for every word and every state: pop, a pop that only tries, a pop that waits, push and pushw"
run core isa_setn  "does what docs/ISA.md says, for every word and every state: setn"
run core isa_sys   "does what docs/ISA.md says, for every word and every state: crc0 crc1 polyh polyl line pinx frame sett"
run core isa_outc  "does what docs/ISA.md says, for every word and every state: outc"
run core isa_inc   "does what docs/ISA.md says, for every word and every state: inc"
run core isa_outs  "does what docs/ISA.md says, for every word and every state: outs"
run core isa_wio   "does what docs/ISA.md says, for every word and every state: outw, inw and relw on 2, 4, 8 or 16 pins"
run core isa_misc  "does what docs/ISA.md says, for every word and every state: sig, seek, tget, tput, freeze and arm"
run core isa_rest  "an instruction that is fetched again, a pop that waits, an empty stage: nothing changes"
run core wait      "a wait resumes at the first moment at or after its time at which the pin shows what it waits for"
run core pipe      "every instruction is the word at its thread's pc and finds the thread as its last instruction left it"
run core family6   "the ancestry of threads is a forest with nobody dead in it (six-thread build)"
run core cover   "the situations the four proofs speak about do occur"
run core synccov "so do delays that follow a line: the edge early, on time, late, and none"
run fifo prove   "a host FIFO returns the bytes pushed, in order, and nothing else"
run fifo cover   "a byte travels through a full FIFO"
exit $fail
