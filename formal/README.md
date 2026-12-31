# Proofs

The tests in this repository compare the chip with a model on programs that were run. The proofs here
are about every program and every input at once: a solver is asked whether any run at all breaks a
property, and answers no.

They are written for [SymbiYosys](https://github.com/YosysHQ/sby) and proved by k-induction with the
Yices solver, so each holds for runs of any length, not up to a bound. CI runs them on every push
(`.github/workflows/formal.yaml`). To run them yourself, with the OSS CAD Suite on the path:

    sh formal/run.sh             # every proof, one line each
    python3 formal/planted.py    # break the chip 138 ways; every proof must stop passing

## What is proved

The core (`src/moirai_core.v`) is proved on its own. Its program memory, its pins, the host FIFOs, the
trace and the data memory are free inputs: the solver may make them do anything in any cycle. So "for
every program" also means for a program that changes under the chip's feet, and for memories that
answer whenever they like. The trace and data memory (`src/moirai_tape.v`), the host port
(`src/moirai_host.v`) and the FIFOs are proved the same way, each on its own with free surroundings;
the few things one of them assumes of another are asserted in the other's proof.

The number of threads is a build option. Unless its name says otherwise, a task is run on the 14-thread
build, which is the one laid out; the rules whose logic depends on the number (the tree that finds the
oldest thread, and everything about families) are also proved for 16.

| Proof | Statement |
|---|---|
| `core order16`, `order14`, `order12`, `order9` | **The order rule.** Whenever no ready thread has waited 32 cycles or more, the thread picked is the ready thread with the earliest logical time, and among several with the same time the one with the lowest id. A thread is never picked while it is still in the pipeline. A thread that steps in time and keeps the processor without going back to the pick does so only where the pick would have chosen it: its new time is strictly before the present cycle and nobody is ready. Proved for the 16-, 14-, 12- and 9-thread builds; the tree that finds the oldest thread is laid out differently in each. |
| `core past` | **The past is addressable.** Take any logical time t. What the pins were at t can be found at `hist[now - t]` for the next 16 cycles, and an instruction that runs with logical time t up to 15 cycles late reads exactly those levels. |
| `core future` | **The future is writable, in any order.** Take any cycle c and any pin. Among everything issued for that pin and cycle, by any threads in any order, the schedule holds the strongest order (low beats high beats release) from the moment it is issued until the cycle comes, and at cycle c the pin does what that order says: level, drive enable, open drain. Nothing issued is lost and nothing lands in a cycle it was not meant for. |
| `core late` | **The late flag is never silent.** The flag is raised in the cycle after an instruction that could not keep the contract (a pin write at or beyond the latency, a pin read or wait beyond the history, a `sync` delay whose bit time reaches beyond it, anything at all 31 cycles behind) and in no other cycle. |
| `core sync` | **A bit clock that follows the line.** Whenever the bit time of a `sync` delay still lies inside the history, the thread's next time is what docs/ISA.md says: a bit and a half after the last change of the instruction's pin if there was one within the last bit time before `t`, one bit time after `t` if not; that is the time the thread is given; and it is counted as already due exactly when it is. Pins 24 and 26 are high exactly when their two lines are low and were low a cycle earlier, at every place in the history. |
| `core isa_pin` ... `isa_misc`, `isa_rest` | **Every instruction does what the manual says.** `isa_props.vh` holds the instruction set written out a second time, as one procedure that follows the reference model (`tools/golden.py`) statement for statement. For every instruction word and every state, the chip agrees with it on: the value of any register afterwards; the thread's flag, loop counter, frame and next pc; any frame's CRC, polynomial, run monitor, line level, pin remap and memory pointer; what is ordered for any pin (level or release; nothing for the others); what is popped from the host FIFOs, recorded for the trace and stored in the data memory; the length of a plain delay; and that an instruction which finds a port busy, or a pop that waits, changes nothing. One proof per opcode (sixteen), which only hands the solver smaller questions, and `isa_rest` for the cycles in which no instruction takes effect. |
| `core wait` | **Where a wait resumes.** A wait for a level resumes at the first moment at or after the thread's time at which the pin has that level, a wait for an edge at the first moment after it at which the pin changes that way. An instruction runs some cycles after its own time, so the answer may already be in the history: the thread resumes at once exactly when the event lies between its time and now, and then at the earliest such moment; otherwise it is parked with this wait's pin and kind, and a parked thread resumes in the first cycle whose newest sample shows the event, with that cycle as its time. The watching starts where the look back ended. |
| `core pipe` | **The pipeline cannot be seen.** (1) Every instruction executed is the word the program memory holds at its thread's pc. (2) Take any thread: every one of its instructions is at the pc, and sees the flag, the loop counter and the frame, that its previous instruction handed on (or that its start gave it), whatever happened in between: other threads, a guess at the next word that was wrong, a word fetched again, a run without going back to the queue. |
| `core family6`, `fam14_0` to `fam14_13`, `fam16_0` to `fam16_15` | **Families.** The ancestry that `spin`, `cut`, `usurp` and `end` keep is a forest with nobody dead in it: no thread is its own ancestor, every ancestor is still there, an ancestor's ancestor is an ancestor, any two ancestors of a thread are one above the other, and the parent is the nearest. Whoever is in the pipeline is alive. Proved for the 14-thread build that is laid out and for the 16-thread build, a thread at a time (see below), and for a six-thread build in one piece. |
| `core kin14`, `kin16` | **What the family instructions do.** With the forest taken as given for the state an instruction finds, the manual's sentences are proved for any thread. `spin`: the child takes the lowest free number, starts at the forker's instant, has the forker as its parent and the forker's ancestors as its own; nobody else appears. `cut`: every descendant of the cutting thread is gone, and nobody else. `usurp`: the parent and the parent's other descendants are gone; the usurper has the parent's ancestors and the parent's parent from then on; its own descendants stay and no longer count the parent among their ancestors; nobody else is touched. `end`: the thread is gone, from every ancestry too. `join`: a thread that joins goes on at once exactly when it has no descendant left; a thread that waits for its descendants always has one; and it resumes only when the last one ends, with the time of that end. No other instruction frees anybody. |
| `fifo prove` | **The host FIFOs.** Take any position in the stream. The byte pushed there is the byte that comes out there; the level is the number pushed minus the number popped, never above the depth; `full` and `not empty` say what the level says. |
| `tape prove` | **The trace and data memory.** Take any word of the SRAM. (1) It holds what its writers left there, each write applied in the cycle it was made: a record, a word from the host, a half from a thread. A thread's store that is still waiting for the memory port is already in the word a thread loads, and the word the host port is handed is the word in the SRAM whenever the port is told it has it. Nothing is lost and nothing is made up. (2) There is one access in a cycle, with the address, the data and the mask of whoever has the turn, and a frozen ring is not written. (3) A thread's record waits unchanged until it is written; a record that finds the ring full raises `full`; an edge that takes the place of one still waiting raises `edge lost`; nothing waits in a frozen ring, so nothing old turns up when it is armed again. (4) Every record is written after a word that holds the upper 28 bits of its time, with only records of that epoch in between and at most 32 of them. (5) Once the host has named the ring's first word and emptied the ring, no record is written below that word. |
| `host prove` | **The host port.** The protocol in the header of `src/moirai_host.v`, stated against an SPI receiver written for the proof, which knows bytes and nothing else. Every data byte of a write has its effect in the next cycle and at no other time: the five control pulses, a byte pushed once to the FIFO named, a pointer, a setting. A thread start, a program word and a data word are offered with exactly the bytes sent, at the address sent, and nothing about them changes while they wait to be taken. Every bit sent to the host is that bit of the byte the protocol names; a memory word is taken whole, and the next one is asked for exactly once for every word read. `word not ready` is raised exactly when a word is read that had not arrived, `write lost` exactly when the host sends on top of something not yet taken or into a full FIFO, and each is lowered only by what the protocol says lowers it. |

The first three are the three legs the architecture stands on. Together with the fourth they say:
as long as the flag stays down, which thread the single processor happened to serve first cannot be seen
at the pins, because reads come from the instruction's own time and writes land at the instruction's own
time plus the latency, merged by a rule that does not depend on order.

Each `cover` task shows that the situations the proofs speak about are reached (a scheduled drive
arriving at a pin, a read nine cycles back, a pick among several ready threads, a late flag), so none of
the proofs holds for want of activity.

## What is assumed

- The run starts from reset.
- The latency setting is between 1 and 16 and does not change while threads run. That it is
  between 1 and 16 is no longer taken on trust: the host port clamps what it is sent, and its proof
  asserts the range (`host_props.vh`). (A host that rewrote it mid-run would move the slot that
  effects are filed under.)

- In `pipe`: the program memory returns the same word whenever the same address is read (the program is not
  rewritten while it runs).
- In `pipe` and `wait`: no thread is its own ancestor. That is one of the statements of the family proofs.
- In the family proofs: the thread picked is a ready one, which is what `order` proves.
- In `kin`: the forest, of the state before each instruction. In `sync`, `wait` and `pipe`: the thread in
  the pipeline is one that exists (a statement of the family proofs; it matters in builds with fewer than
  sixteen threads).
- In `tape`: the SRAM returns what was written to it (it is modelled for one word, any word); a record or a
  store is offered only when there is room, which the core's proofs assert; and for statement (5), the host
  leaves the ring's first word alone once it has emptied the ring, and sets the read pointer inside it.
- In `host`: an acknowledge answers a request (asserted in the core's and the memory's proofs; for a program
  word it is one gate in `src/project.v`).

Nothing else. In particular nothing is assumed about the program.

## The family proofs, a thread at a time

The five statements about the ancestry need each other (`usurp` uses all of them), and all of them for all
threads at once is too much for the solver beyond six threads: six take under a minute; seven did not
finish in four minutes and sixteen not in nine, with Yices, z3 or ABC's PDR. The tasks `fam14_k` and
`fam16_k` each ask less. Task k proves the statements about thread k, and takes as given that all the
statements about all the threads held in the cycle before.

A task for every thread then proves all the statements in every cycle. Suppose one of them failed in some
run, and take the first cycle in which any does. Up to that cycle all of them held, so in the task of the
thread that statement is about, everything the task assumes is true of this run, and the task would have
reported the failure. Every task passes, so there is no first failure.

A task takes about eight minutes for 14 threads; `formal/run.sh` runs them side by side.

The first version of these tasks passed for the wrong reason. A property written inside a clocked block is
looked at one step after the state it speaks of, and that was the very state the assumption covered, so
each task assumed what it was meant to prove. The planted faults showed it: three of four went unnoticed.
The statements are now checked on the state as it is, in the same step, and every planted fault makes its
task fail.

## How the proofs were tested

A proof can pass because the property is weaker than it reads. `formal/planted.py` plants 138 faults in
the RTL, one at a time, and runs the proof that should object. All are caught.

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
  its descendants' ancestry, a new thread does not inherit its grandparents. The four in the families are
  planted a second time for the proof by threads (14 threads, the task of thread 3), and one more in the
  order of the 14-thread build.
- Fourteen in what the family instructions do: `cut` frees the whole of the parent's family, `usurp`
  spares the parent, the usurper keeps its own ancestors, a new thread takes the highest free number or
  starts at the present cycle, an end wakes a joining ancestor that still has another descendant (the bug
  the lockstep test found on 25 December), the last end does not wake it, a thread that forks and joins in
  one instruction goes on at once. Two of them went unnoticed by the first version of this proof, which
  assumed the forest of the state an instruction leaves as well as of the one it finds.
- Six in the write-back, where late decisions choose a value and registers choose where it goes: an
  instruction that is tried again steps the data pointer, writes its register or reports its mark twice; a
  thread that runs on is put away as if it waited; a thread that is put away keeps its old program counter
  or its old time.
- Eighteen in the trace and data memory: a record lands on the word a thread has loaded and the thread
  keeps its copy, the host keeps its copy of a word a thread stores to, a store patches the other half, a
  host write does not wait for a store, a read goes on after the host has moved its address, a record that
  finds the ring full is dropped without the flag, an epoch word is left out, the ring wraps to word 0.
- Sixteen in the host port: the next memory word is asked for a byte early (which also takes a word after
  the last one read: the first version of this logic did exactly that, and a test on the whole chip found
  it), a word that had not arrived is sent without the flag, a byte for a full FIFO is dropped in silence,
  a program word is offered after three bytes, bytes are shifted out the wrong way.

"Caught" means the proof no longer goes through. For most faults the solver shows a state in which the
property breaks one cycle later; whether that state can be reached from reset is not part of its answer.
The lockstep test's own planted bugs (`tools/planted.py`) are the check that runs from reset.

## Is it still the same machine

    sh formal/same.sh <commit>        # 14 threads; add 16 for the other build

compares the kernel of another commit with the one here: every register and every output is paired by name,
and Yosys proves that from equal states and equal inputs each pair is equal one clock later (`equiv_make`,
`equiv_simple`). With equal reset values that is equality for ever. It is the check for a change that is
meant to alter the circuit and not the machine, such as the write-back of 28 December
([docs/VERIFICATION.md](../docs/VERIFICATION.md)). It assumes the lemma of `kin14` and `kin16`, that the
thread in stage X is ready.

## Is the netlist that machine

    python3 formal/lec.py <netlist.v> <cells.lib> [work directory] [faults]     # needs yosys and yosys-abc

asks the same of the layout: is the netlist the layout flow wrote the machine the RTL describes? The RTL and
the netlist are put side by side with the same inputs, and ABC's signal correspondence (`scorr`) proves by
induction that no output of the chip and no pin of the two memories can ever differ, starting from every
flip-flop at 0; Yosys proves for each of the two alone that one clock with reset low leaves it in a state that
does not depend on the state before, which ties that start to a real reset. Nothing is paired by name: which
flip-flop is which register, which registers synthesis removed and which it built upside down, ABC has to find
or the proof fails. The header of the script says what is taken for granted (the memory macro, one clock, x
read as 0), and [docs/VERIFICATION.md](../docs/VERIFICATION.md) has the numbers: 192,838 AND gates and 8,254
flip-flops for the pair, 210 rounds, 39 minutes, and 24 planted faults of 24 found. CI runs it on the netlist of
every layout (job `lec` of the `gds` workflow).

## Can a program be late

The proofs above are about the kernel whatever the program. They say that the late flag tells the truth; they
cannot say that a given program keeps it down. A test can, for the inputs it tried.

    python3 formal/late/late.py                # every case of formal/late/cases.py; needs yosys, a C compiler, numpy, iverilog
    python3 formal/late/late.py --lemmas free  # the three facts below, for the graph of one environment; needs yosys-abc
    python3 formal/late/late.py --load "uart,BIT=52" --go uart.uart --env free --lat 15 --far 51    # a case of one's own

asks it for a program, a latency and a description of the outside, for every input that description allows and
for runs of any length. The answer is "never late", with the lag of the latest pin write the program can ever
make (one more is the least latency it can be given), or the shortest run that ends in the late flag.

**The search.** Yosys turns `src/moirai_core.v`, as it is, with `formal/late/top.v` around it into a graph of
63,000 AND gates and 2,400 flip-flops. The program memory is outside the graph: the search has the program as
a table. The graph is simulated in three values, 0, 1 and unknown (`tern.c`: an AND with a known 0 is a known 0
whatever the other input, so what comes out known is what the circuit does for every way of filling in the
unknowns). What decides a program's timing is kept known: where every thread is and what it waits for, every
thread's time, the pipeline. Data is unknown: the host's bytes, the level of every pin the environment has no
rule for, the registers those reach, the CRC and run-length registers. One state of the search therefore stands
for every state of the chip that differs from it only in data. From the reset state the search goes cycle by
cycle, breadth first, to every state that can follow, trying both values of each input that has a rule (the pins
of the environment, the host starting a thread, the trace memory taking a record), and stops when no state is
new. In every state it visits the late flag must be known to be down.

Where something that decides timing comes out unknown, the search decides it both ways and goes on with both:
a branch on data, a counted loop, a host byte that is there or not, whether a thread asleep on a free pin wakes
in this cycle, where the look back through the history finds the edge an instruction waits for (every place the
instruction's lag and the known part of the history allow, and nowhere). Deciding a net of the circuit both
ways can only add runs, never lose one. If something unknown is left that nothing on that list accounts for,
the search stops and says so; it does not guess.

**Three facts make it finite, and they are proved** (`lemmas.py`). Each is about one step of the kernel from any
state whatever, so each is a question about a circuit without memory: two copies of the next-state function
over the same free inputs and state, related as the fact says, and ABC (`&cec`) proves that what the fact says
of the two next states cannot fail. Each proof is run again with its condition removed and has to fail.

| Lemma | Statement | ABC |
|---|---|---|
| `shift` | **The kernel has no absolute time.** Add one to `now`, to every thread's time and to the time of the instruction in X, and turn the pins' schedule by one slot: the next state is the next state of the original shifted the same way, and what the kernel asks of its surroundings is the same. So the search shifts every state back to `now` = 0, and the 65,536 values of the clock are one. Two things are excepted, and every visited state is checked for them: the instruction `since` (it copies the time into a register, where it is data) and a thread number past the last thread. | 17 s |
| `dead` | **What the search sets to zero cannot matter.** Two states that differ only in the registers of stage X while X is empty and not about to be handed a follow-on instruction, in those of stage D and the program memory's output while D is empty, and in the instruction register while X is empty, ask the same of their surroundings and go to states that again differ only so. | 8 min |
| `timer` | **A sleeping thread's time matters only by being `now` or not.** Two states that differ only in the time of threads waiting for a time, where neither time is `now`, go to states that differ only there. So a timer further off than a limit can be kept as "far": every cycle it either stays far or is exactly at the limit. | 20 s |

Everything else the search drops, it drops by calling it unknown, which needs no proof: the fields of free
threads, the time of a thread that waits for a pin, a byte or its children, the history of pins without a rule,
history older than a case says anyone looks, registers of which one bit is unknown, and (where a case asks for
it) loop counters, so that a counted loop may end at any turn.

**A bit time that is not a number.** A program takes its bit time from a register, and a proof for 52 cycles
to the bit says nothing of 53. So a case may name registers whose content is unknown to the search (`anyd`).
One thing is assumed of such a register: every delay taken from it is longer than the limit for "far" plus the
lag of the instruction that takes it. Then the thread goes to sleep (the delay is not already over), and its
timer is far from the moment it is set, which is all the search keeps of a timer anyway. The search reports the
largest lag it met at such an instruction, and with it the least delay for which the assumption holds: in a run
with any longer delay, the first instruction to break the assumption would need a larger lag than any state the
search visited has, and until that instruction the run is inside the visited states. So the proof is for every
bit time from that number up. With the limit at 1 that is 18 cycles for the UART and 12 for the SPI controller.

**The environment** is a Verilog module (`formal/late/env/`) that passes the pins on and says, cycle by cycle,
whether what the world just did is allowed. `free.v` allows everything. `spi_target.v` is an SPI controller
with a least clock period, least high and low times, and setup, hold and width for chip select. An environment
that is stricter than it reads proves less than it seems to (the first version of this one kept the clock 12
cycles apart whatever its period said, through a hold counter). So each environment has outputs for the
tightest things it claims to allow, the shortest period among them, and a case passes only if the search saw
every one.

**The cases** (`cases.py`), on the 14-thread kernel. "Free" means any level in any cycle, and for the host:
bytes or none at any time.

| Case | Around the program | Latency | Result | States |
|---|---|---|---|---|
| `spi_target` | `fw/spi_target.s`; SCK 4 cycles or more to the bit (15 MHz), any duty cycle; chip select 12 cycles of setup, hold and width; MOSI free | 6 | **never late**; the latest pin write runs at lag 5 | 130,857 |
| `spi_target_3` | the same, SCK at 3 cycles | 6 | late 56 cycles from reset | |
| `spi_target_cs` | the same at 4 cycles, chip select timing 6 cycles | 6 | late 20 cycles from reset | |
| `spi_target_lat5` | the same at 4 cycles | 5 | late 64 cycles from reset | |
| `uart` | `fw/uart.s`, both directions, at 52 cycles to the bit, loop counters exact; RX free, the host free | 15 | **never late**; the latest pin write runs at lag 14 | 592,867 |
| `uart_any` | the same for **every bit time of 18 cycles or more** (3.3 Mbaud at 60 MHz): the bit time unknown, loop counters unknown | 15 | **never late**; lag 14 | 64,940 |
| `uart_lat14` | the same | 14 | late 36 cycles from reset | |
| `spi` | `fw/spi.s`, the controller, for **every half bit of 12 cycles or more**; MISO free, the host free | 11 | **never late**; the latest pin write runs at lag 10 | 1,451 |
| `spi_lat10` | the same | 10 | late 134 cycles from reset | |
| `uart_spi` | the two together, each in its own frame, the second started 24 cycles or more after the first | 16 | **late** 42 cycles from reset | |

Each of the first five cases that are expected to be late is a proved one with one number changed. They are
there so that "never late" is not the only answer the search has been seen to give, and they show how near the
edge each proof is. The last one is a finding.

The UART's number was not expected: two of its tests run at latency 10 and pass. The search's way to lag 14 is a
stop bit that reads low while the transmitter has a start bit due. The receiver's error path is four
instructions and a branch guessed wrongly; it then finds the line high already and a new falling edge already
in the history, and each of those two waits, since another thread is ready, ends in a fresh pick, which the
receiver wins both times because its time is the older. The transmitter's start bit is issued 14 cycles
after its time. No test had that coincidence in it. At latency 10 it raises the late flag and moves one edge of
one byte by a few cycles, which no UART will notice; but the promise that pins are exact while the flag is down
needs 15 here ([docs/ISA.md](../docs/ISA.md), "Order and latency").

**Held against a simulator** (`simcheck.py`). The search rests on Yosys's reading of the RTL, on the names of
2,400 state bits being the right ones, and on its own shifting, forgetting and deciding. So for every proved
case random runs that the environment allows (two of 30,000 cycles) are made with the graph and then given to
Icarus Verilog, which runs the RTL itself and writes down every register in every cycle. In every cycle the
graph's state must be the simulator's, bit for bit; the simulator's state must lie inside a state the search
visited, and the search's own next states must include one that holds where the simulator goes; a timer the
search calls far must be far; and the runs must execute every instruction the search executed. While this was
being built that comparison caught the checker itself following a wrong state, and nothing else; the wrong
environment above was caught by following one waveform by hand, which is why environments now carry their own
evidence.

**What is assumed**, beyond the environment of each case:

- It is the kernel alone. The trace memory appears as the one signal the kernel waits for: a thread's record
  is taken within eight cycles (`rec_k`; two in the case `uart`, the largest). `moirai_tape.v` writes one
  record a cycle and a thread's last, so that is seven records in front of it: a time stamp, a thread the host
  starts, traced pins that change. With two cycles or four in place of eight the results are the same. The
  two host settings that add records to instructions are off.
- The data memory answers whenever it likes; a program that uses it is found late (none of the three does).
- The host does not kill threads or change the program while it runs; several threads are started at least
  64 cycles apart (a start is three bytes on the host port).
- The run starts from reset, and reset leaves every register of the kernel at zero.
- Visited states are remembered by a 128-bit hash.
- Yosys's reading of the RTL, as in every proof here; the comparison with Icarus Verilog is a check of it on
  60,000 cycles a case, not a proof.

**Two programs together are late, at any latency.** `uart_spi` starts the UART and then, 24 cycles or more
later, the SPI controller, at latency 16, which is as far as the chip's schedule reaches. The SPI program's
first instant is five instructions, the fifth of which lowers chip select. If the host's start lands in the
cycle in which the UART's receiver has a stop bit to check, right behind a look of the transmitter for its
next byte, the receiver goes first, having the lower number: three instructions and a wait that is already
satisfied, which costs a new pick. The new thread's five instructions then run at lags 12 to 16, and at 16
the write to chip select has missed its slot. Nothing is wrong with either program, and the flag says what happened, but it means that for
these two there is no latency at which the flag is certain to stay down, so long as the host may start the
second at any moment. The test `three_at_once` runs them (and an I2C target) at latency 15 without the flag;
it starts them once.

**What it does not reach.** The search visits every combination of the states of the threads it is given, and
it is 800 lines of Python around a C loop: the UART with exact loop counters is 600,000 states and three
minutes on two cores, the two programs above took 700,000 states to reach their late one. For the I2C target
an environment was tried in which the chip's own pull on the data line comes back to it: 1.7 million states
and no end. The full-speed USB device with its pins free is late within a hundred cycles, as it must be (it
follows a line that has rules), and an environment with those rules has not been written. So what is proved
is three programs, each alone; for programs together the rule of `docs/ISA.md` stands (allow for the sum of
what can coincide), and the late flag.

CI runs the lemmas for both environments and every case on each push (workflow `late`).

## What is not proved

- **The pads and the glue.** The two synchronising flip-flops on every input, the reset synchroniser and
  the wiring between the proved blocks (`src/project.v`, `src/moirai_sys.v`) are covered by simulation only,
  as far as what they are meant to do goes; that the netlist has them as the RTL does is part of the proof
  above. The SRAM itself is a macro and is in no proof.
- That whole visits of threads happen in the model's order from end to end. `order` proves each pick and
  `pipe` that the pipeline hands every thread its own state; that the two add up to the model's schedule is
  the lockstep test's job.
- That a program other than the three above keeps the late flag down for every input, or that those three
  do so together.
- Anything about electrical timing, or about the layout below its netlist.
