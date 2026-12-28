# Proofs

The tests in this repository compare the chip with a model on programs that were run. The proofs here
are about every program and every input at once: a solver is asked whether any run at all breaks a
property, and answers no.

They are written for [SymbiYosys](https://github.com/YosysHQ/sby) and proved by k-induction with the
Yices solver, so each holds for runs of any length, not up to a bound. CI runs them on every push
(`.github/workflows/formal.yaml`). To run them yourself, with the OSS CAD Suite on the path:

    sh formal/run.sh             # every proof, one line each
    python3 formal/planted.py    # break the chip 76 ways; every proof must stop passing

## What is proved

The core (`src/moirai_core.v`) is proved on its own. Its program memory, its pins, the host FIFOs, the
trace and the data memory are free inputs: the solver may make them do anything in any cycle. So "for
every program" also means for a program that changes under the chip's feet, and for memories that
answer whenever they like.

| Proof | Statement |
|---|---|
| `core order16`, `order12`, `order9` | **The order rule.** Whenever no ready thread has waited 32 cycles or more, the thread picked is the ready thread with the earliest logical time, and among several with the same time the one with the lowest id. A thread is never picked while it is still in the pipeline. A thread that steps in time and keeps the processor without going back to the pick does so only where the pick would have chosen it: its new time is strictly before the present cycle and nobody is ready. Proved for the 16-, 12- and 9-thread builds; the tree that finds the oldest thread is laid out differently in each. |
| `core past` | **The past is addressable.** Take any logical time t. What the pins were at t can be found at `hist[now - t]` for the next 16 cycles, and an instruction that runs with logical time t up to 15 cycles late reads exactly those levels. |
| `core future` | **The future is writable, in any order.** Take any cycle c and any pin. Among everything issued for that pin and cycle, by any threads in any order, the schedule holds the strongest order (low beats high beats release) from the moment it is issued until the cycle comes, and at cycle c the pin does what that order says: level, drive enable, open drain. Nothing issued is lost and nothing lands in a cycle it was not meant for. |
| `core late` | **The late flag is never silent.** The flag is raised in the cycle after an instruction that could not keep the contract (a pin write at or beyond the latency, a pin read or wait beyond the history, a `sync` delay whose bit time reaches beyond it, anything at all 31 cycles behind) and in no other cycle. |
| `core sync` | **A bit clock that follows the line.** Whenever the bit time of a `sync` delay still lies inside the history, the thread's next time is what docs/ISA.md says: a bit and a half after the last change of the instruction's pin if there was one within the last bit time before `t`, one bit time after `t` if not; that is the time the thread is given; and it is counted as already due exactly when it is. Pins 24 and 26 are high exactly when their two lines are low and were low a cycle earlier, at every place in the history. |
| `core isa_pin` ... `isa_misc`, `isa_rest` | **Every instruction does what the manual says.** `isa_props.vh` holds the instruction set written out a second time, as one procedure that follows the reference model (`tools/golden.py`) statement for statement. For every instruction word and every state, the chip agrees with it on: the value of any register afterwards; the thread's flag, loop counter, frame and next pc; any frame's CRC, polynomial, run monitor, line level, pin remap and memory pointer; what is ordered for any pin (level or release; nothing for the others); what is popped from the host FIFOs, recorded for the trace and stored in the data memory; the length of a plain delay; and that an instruction which finds a port busy, or a pop that waits, changes nothing. One proof per opcode (sixteen), which only hands the solver smaller questions, and `isa_rest` for the cycles in which no instruction takes effect. |
| `core wait` | **Where a wait resumes.** A wait for a level resumes at the first moment at or after the thread's time at which the pin has that level, a wait for an edge at the first moment after it at which the pin changes that way. An instruction runs some cycles after its own time, so the answer may already be in the history: the thread resumes at once exactly when the event lies between its time and now, and then at the earliest such moment; otherwise it is parked with this wait's pin and kind, and a parked thread resumes in the first cycle whose newest sample shows the event, with that cycle as its time. The watching starts where the look back ended. |
| `core pipe` | **The pipeline cannot be seen.** (1) Every instruction executed is the word the program memory holds at its thread's pc. (2) Take any thread: every one of its instructions is at the pc, and sees the flag, the loop counter and the frame, that its previous instruction handed on (or that its start gave it), whatever happened in between: other threads, a guess at the next word that was wrong, a word fetched again, a run without going back to the queue. |
| `core family6` | **Families.** The ancestry that `spin`, `cut`, `usurp` and `end` keep is a forest with nobody dead in it: no thread is its own ancestor, every ancestor is still there, an ancestor's ancestor is an ancestor, any two ancestors of a thread are one above the other, and the parent is the nearest. Whoever is in the pipeline is alive. **Proved for a build with six threads**; see below. |
| `fifo prove` | **The host FIFOs.** Take any position in the stream. The byte pushed there is the byte that comes out there; the level is the number pushed minus the number popped, never above the depth; `full` and `not empty` say what the level says. |

The first three are the three legs the architecture stands on. Together with the fourth they say:
as long as the flag stays down, which thread the single processor happened to serve first cannot be seen
at the pins, because reads come from the instruction's own time and writes land at the instruction's own
time plus the latency, merged by a rule that does not depend on order.

Each `cover` task shows that the situations the proofs speak about are reached (a scheduled drive
arriving at a pin, a read nine cycles back, a pick among several ready threads, a late flag), so none of
the proofs holds for want of activity.

## What is assumed

- The run starts from reset.
- The latency setting is between 1 and 16 and does not change while threads run. (The host port
  accepts nothing else; a host that rewrote it mid-run would move the slot that effects are filed
  under.)

- In `pipe`: the program memory returns the same word whenever the same address is read (the program is not
  rewritten while it runs).
- In `pipe` and `wait`: no thread is its own ancestor. That is one of the statements of `family6`, proved
  there for six threads and taken on trust for sixteen.
- In `family6`: the thread picked is a ready one, which is what `order` proves.

Nothing else. In particular nothing is assumed about the program.

## How the proofs were tested

A proof can pass because the property is weaker than it reads. `formal/planted.py` plants seventy-six
faults in the RTL, one at a time, and runs the proof that should object. All are caught.

- Twenty-five in the kernel: the last writer wins in the schedule, a tie in the pick goes to the higher id,
  one history sample is skipped, the late flag forgets the 31-cycle rule, and so on. Two were not caught at
  first, and each pointed at a missing statement: that a thread in the pipeline cannot be picked again, and
  that a FIFO holds nothing that was not pushed. Both are now proved.
- Thirty-three in the instruction set: `sub` adds, `shr` looks at three bits of the count, NRZI changes the
  line for a 1, the CRC is fed the bit after inversion, `djnz` loops once more, `call` saves its own address,
  `crc1` ignores the width, a pop fills one half of the register, `tget` does not step the pointer, an
  instruction that is fetched again writes its register all the same, and so on, at least one for every
  opcode.
- Six in the waits: of several edges in the history the latest is taken, a wait for a level does not look
  at its own instant, a parked thread wakes on the other edge or is given the cycle after.
- Two that came from `tools/mutate.py`, which changes one operator at random and runs the lockstep test: a
  thread that runs on to the present instant (where another thread may be due first), and a kill that leaves
  a word in the pipeline valid. Lockstep missed both. The first was not covered by any proof either, and is
  now a statement of `order`.
- Ten in the pipeline and the families: a thread runs on with a word from the wrong address, a thread
  entering X gets the flag of the thread before it, a pop that waits moves on, a thread that ends stays in
  its descendants' ancestry, a new thread does not inherit its grandparents.

"Caught" means the proof no longer goes through. For most faults the solver shows a state in which the
property breaks one cycle later; whether that state can be reached from reset is not part of its answer.
The lockstep test's own planted bugs (`tools/planted.py`) are the check that runs from reset.

## What is not proved

- **Families for sixteen threads.** The five statements about the ancestry need each other (usurp uses all
  of them), and together they are too much for the solver beyond a few threads: six threads take under a
  minute; seven did not finish in four minutes, nine not in nine (with Yices; z3 did no better), sixteen not
  in nine, and taking the cases one at a time did not help. The RTL is the same text for any number of threads, so the six-thread proof says the
  rules are right; it does not prove the sixteen-thread netlist. What `cut`, `usurp` and `join` then do
  with the ancestry (who is freed, who wakes) is not stated as a property at all; the lockstep test covers it.
- **The surroundings of the core.** The trace and data memory, the host port and the pads are free inputs
  to these proofs; their own logic is covered by simulation only, except the FIFOs.
- That whole visits of threads happen in the model's order from end to end. `order` proves each pick and
  `pipe` that the pipeline hands every thread its own state; that the two add up to the model's schedule is
  the lockstep test's job.
- Anything about timing or the layout.
