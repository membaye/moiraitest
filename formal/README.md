# Proofs

The tests in this repository compare the chip with a model on programs that were run. The proofs here
are about every program and every input at once: a solver is asked whether any run at all breaks a
property, and answers no.

They are written for [SymbiYosys](https://github.com/YosysHQ/sby) and proved by k-induction with the
Yices solver, so each holds for runs of any length, not up to a bound. CI runs them on every push
(`.github/workflows/formal.yaml`). To run them yourself, with the OSS CAD Suite on the path:

    sh formal/run.sh             # every proof, one line each
    python3 formal/planted.py    # break the chip 25 ways; every proof must stop passing

## What is proved

The core (`src/moirai_core.v`) is proved on its own. Its program memory, its pins, the host FIFOs, the
trace and the data memory are free inputs: the solver may make them do anything in any cycle. So "for
every program" also means for a program that changes under the chip's feet, and for memories that
answer whenever they like.

| Proof | Statement |
|---|---|
| `core order16`, `order12`, `order9` | **The order rule.** Whenever no ready thread has waited 32 cycles or more, the thread picked is the ready thread with the earliest logical time, and among several with the same time the one with the lowest id. A thread is never picked while it is still in the pipeline. Proved for the 16-, 12- and 9-thread builds; the tree that finds the oldest thread is laid out differently in each. |
| `core past` | **The past is addressable.** Take any logical time t. What the pins were at t can be found at `hist[now - t]` for the next 16 cycles, and an instruction that runs with logical time t up to 15 cycles late reads exactly those levels. |
| `core future` | **The future is writable, in any order.** Take any cycle c and any pin. Among everything issued for that pin and cycle, by any threads in any order, the schedule holds the strongest order (low beats high beats release) from the moment it is issued until the cycle comes, and at cycle c the pin does what that order says: level, drive enable, open drain. Nothing issued is lost and nothing lands in a cycle it was not meant for. |
| `core late` | **The late flag is never silent.** The flag is raised in the cycle after an instruction that could not keep the contract (a pin write at or beyond the latency, a pin read or wait beyond the history, a `sync` delay whose bit time reaches beyond it, anything at all 31 cycles behind) and in no other cycle. |
| `core sync` | **A bit clock that follows the line.** Whenever the bit time of a `sync` delay still lies inside the history, the thread's next time is what docs/ISA.md says: a bit and a half after the last change of the instruction's pin if there was one within the last bit time before `t`, one bit time after `t` if not; that is the time the thread is given; and it is counted as already due exactly when it is. Pins 24 and 26 are high exactly when their two lines are low and were low a cycle earlier, at every place in the history. |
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

Nothing else. In particular nothing is assumed about the program.

## How the proofs were tested

A proof can pass because the property is weaker than it reads. `formal/planted.py` plants twenty-five
faults in the RTL, one at a time (the last writer wins in the schedule, a tie in the pick goes to the
higher id, one history sample is skipped, the late flag forgets the 31-cycle rule, and so on) and runs
the proof that should object. All twenty-five are caught. Two were not at first, and each pointed at a
missing statement: that a thread in the pipeline cannot be picked again, and that a FIFO holds nothing
that was not pushed. Both are now proved.

## What is not proved

- That each instruction does what the instruction set says (registers, flags, the bit engine). That is
  covered by the lockstep test against the reference model, not by proof.
- That whole visits of threads happen in the model's order from end to end. The proofs cover the pick
  and the two buffers; the pipeline's squash and retry logic between them is covered by lockstep and
  by the planted bugs of `tools/planted.py`.
- The trace and data memory port, and the host port.
- Anything about timing or the layout.
