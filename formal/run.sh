#!/bin/sh
# Runs every proof and prints one line for each.  Needs SymbiYosys (sby), Yosys and the Yices solver, for
# example from the OSS CAD Suite.  Usage: sh formal/run.sh     (exit status 0 only if all of them pass)
#   sh formal/run.sh fam16    only the family proofs of the 16-thread build (the longest by far)
#   sh formal/run.sh rest     everything else
cd "$(dirname "$0")" || exit 1
fail=0
what=${1:-all}
echo "| proof | what it shows | result | seconds |"
echo "|---|---|---|---|"
run() {  # file task description.  The table goes to standard output; the end of a log that did not pass, to standard error.
  s=$(date +%s)
  sby -f -d "$1_$2" "$1.sby" "$2" > "$1_$2.log" 2>&1
  r=$(sed -n 's/.*DONE (\([A-Z]*\).*/\1/p' "$1_$2.log" | tail -1)
  [ "$r" = PASS ] || { fail=1; echo "--- $1 $2: ${r:-ERROR}" >&2; tail -30 "$1_$2.log" >&2; }
  echo "| $1 $2 | $3 | ${r:-ERROR} | $(( $(date +%s) - s )) |"
}
slices() {  # threads description: the family statements, one task for each thread, several at a time
  # (-d gives every task a directory and a status file of its own.  Without it the tasks of one .sby file
  # share a status file, and two that start together can fail before they have proved anything.)
  s=$(date +%s); r=PASS
  seq 0 $(($1 - 1)) | xargs -P "$(nproc 2>/dev/null || echo 2)" -I{} sh -c "sby -f -d core_fam$1_{} core.sby fam$1_{} > core_fam$1_{}.log 2>&1"
  for k in $(seq 0 $(($1 - 1))); do
    grep -q 'DONE (PASS' "core_fam$1_$k.log" || { r=FAIL; echo "--- core fam$1_$k" >&2; tail -30 "core_fam$1_$k.log" >&2; }
  done
  [ "$r" = PASS ] || fail=1
  echo "| core fam$1_0 to fam$1_$(($1 - 1)) | $2 | $r | $(( $(date +%s) - s )) |"
}
if [ "$what" = fam16 ]; then
  slices 16 "the ancestry of threads is a forest with nobody dead in it: the 16-thread build, a thread at a time"
  run core kin16 "fork, cut, usurp, join and end do to the family what docs/ISA.md says (16 threads)"
  exit $fail
fi
run core order14 "the pick is the earliest ready thread, lowest id first; no thread is issued twice (14 threads, the build that is laid out, as in every proof below that does not say otherwise)"
run core order16 "the same in the 16-thread build"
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
run core family6   "the ancestry of threads is a forest with nobody dead in it (six-thread build, all statements at once)"
slices 14 "the same for the 14-thread build that is laid out, a thread at a time"
[ "$what" = rest ] || slices 16 "the same for the 16-thread build"
run core kin14     "fork, cut, usurp, join and end do to the family what docs/ISA.md says, and a thread that waits for its descendants is never left waiting"
[ "$what" = rest ] || run core kin16 "the same in the 16-thread build"
run core store14   "a thread's saved state is written after every instruction that takes effect, not only when the thread is put away: outside the pipeline it is what the old rule would have left, and only there is it read"
run core store16   "the same in the 16-thread build"
run core kincov    "a cut, a usurp with a sibling, a fork with ancestors, a join that resumes and one that has nothing to wait for all occur"
run core cover   "the situations the four proofs speak about do occur"
run core synccov "so do delays that follow a line: the edge early, on time, late, and none"
run fifo prove   "a host FIFO returns the bytes pushed, in order, and nothing else"
run fifo cover   "a byte travels through a full FIFO"
run tape prove   "trace and data memory: every word is what its writers left there, for the host and for a thread; one access a cycle; a record waits until written; every record follows a word with the rest of its time"
run tape cover   "a host read, a store read back while it waits, a full ring, a ring that wraps"
run host prove   "host port: every byte written has its effect once; what waits to be taken is not touched; every byte read is the one the protocol names; a word not ready or a write that cannot be kept raises its flag"
run host cover   "a memory word read whole, one sent before it arrived, a byte for a full FIFO"
exit $fail
