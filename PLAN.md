# Plan and log: 22 December to the submission

**State of the final version (27 December).** The RTL is frozen at commit `24e3524` and has not changed since. Everything in the table below that is marked done is in `main`, with every Action green on it. What was planned and not done is marked so.

| Planned for | Goal | Outcome |
|---|---|---|
| 22-26 Dec | **First layout.** Push, fix what the flow finds | Done 26-27 Dec: all 16 threads, GDS and precheck green ([docs/LAYOUT.md](docs/LAYOUT.md)) |
| 27 Dec - 2 Jan | **Verilog in, protocol out.** A subset of SystemVerilog testbench code compiled to Moirai | Done 26-27 Dec, and checked three ways ([docs/COMPILER.md](docs/COMPILER.md)) |
| 27 Dec - 5 Jan | Hardware: an FPGA run at 60 MHz against real parts | **Not done.** There is no FPGA board to run it on |
| 27 Dec - 7 Jan | CAN with arbitration, SWD, as firmware only | Done 27 Dec (`fw/can.s`, `fw/swd.s`) |
| 8 Jan | RTL freeze | Frozen 27 Dec |
| 9-13 Jan | Proofs: FIFO, trace pointers, "a killed thread never drives a pin again" | **Not done.** These rest on lockstep and the planted bugs instead |
| 9-13 Jan | Host tools: trace viewer, replay with single-stepping | Partly: `tools/tape.py` decodes a trace and `tools/replay.py` replays a session in the model; no single-stepping |
| 14-16 Jan | Write-up and figures | Figures in `docs/img/`; the write-up is the entrant's own document |

The rest of this file is the log, newest first, as it was written at the time.

Done on 27 December, fifteenth round: the name stays **Moirai**. Block diagrams of the architecture and of the floorplan (`tools/diagrams.py`, `docs/img/`). A draft of the competition write-up. The hold target of the layout raised to 0.1 ns: 72.5 / 44.8 / 112.8 MHz, hold +0.086 ns at the fast corner, every check green (`b066b3b`).

Done on 27 December, fourteenth round: `main` moved to the RTL with the late-flag line (`24e3524`: layout, precheck, gate-level tests green; 73.5 / 45.5 / 112.0 MHz). One of its seven neighbouring layouts (`rc45`) failed with two routing errors, so from here every RTL change gets the full layout and sweep before `main`. **docs/HOW_IT_WORKS.md**: the chip from a line of a program down to the transistors of the cells and of the memory, with the kit's own netlists. **The execute stage was looked at for speed and left alone**: at the slow corner 1,891 register inputs miss 60 MHz, before layout the deepest paths run from the frame number through the frame's state to the CRC registers and from the program memory's output to its own address; that is the depth of the stage, not a path, and a fourth pipeline stage would be a different machine twelve days before the freeze. `tools/mutate.py` rerun: 33 of 40 (was 28 on 22 December). Open from it: lockstep does not compare the `edge lost` flag, is loose about the trace ring across a freeze and re-arm, and rarely writes a `pop` that waits and also joins.

Done on 27 December, thirteenth round: **CAN and SWD, as firmware, with no RTL change.** `fw/can.s` (159 words): a transmitter with arbitration and retry and a receiver with CRC check and acknowledge; the same transmitter in two frames and the receiver in a third are three nodes on three pins, tested on one bus with an independent sender and monitor as the fourth. `fw/swd.s` (111 words) against a model of a debug port. The layout with the late-flag line passed (73.5 / 45.5 / 112.0 MHz). 23 tests.

Done on 27 December, twelfth round: **`main` holds the 75 MHz build**, green in every Action (commit `7300e1c`). **One line of RTL: anything that runs 31 or more cycles behind its time now raises the late flag.** Running compiled programs on the RTL raised the question of what exactly the chip promises when it is behind but touches no pin; letting lockstep compare past that point answered it in the first program tried (the thread pick compares ages in five bits, so a thread 32 behind loses its turn). The comparison now runs up to the flag instead of stopping at the first instruction `LAT` behind, and compares twice as many instructions per program. The hand-written autobaud program had been raising the flag at its start all along; its forks are now a few cycles apart and its test checks. `sv/ws2812.sv` (10 words) and `sv/onewire.sv` (35 words, with a device model shared by the checker and the RTL test) added; `fw/i2c.s` drains a write that was cut short.

Done on 27 December, eleventh round: **the 75 MHz settings passed their own run** (commit `a69437e`: 75.1 / 46.6 / 114.7 MHz, precheck passed) and seven neighbouring layouts all passed at 71 to 76 MHz, so the layout settings are frozen. **The compiler now runs every program three ways**: the source in Icarus Verilog, the compiled code in the reference model, and the compiled code on the RTL, which is held against the model instruction by instruction. The first RTL runs showed what the other two cannot: a simulator does any amount of work in an instant and the chip about a dozen instructions, and two of the examples (the autobaud race, the I2C controller) asked for more. The checker now reports that with the time and the word; the examples were respaced; a fork whose branches begin with delays starts them one after another. New in the compiler: pins that are driven and read (two ports, one number; `open_drain`), a bus model with the chip's round-trip delay and a device model that answers, `sv/i2c.sv` (clock stretching, a time limit as `fork ... join_any`), refusal of expressions where Verilog's 32 bits and the chip's 16 differ, jump threading. Tests: 20 on the RTL (three run compiled programs).

Done on 27 December, tenth round: **the 16-thread chip passes every Action** (flow, precheck, gate-level tests, viewer, lockstep, protocol tests, compiler tests) at commit `2ffdfeb`, and `main` is there. Fifteen more layouts finished; raising the wire capacitance the repair steps assume to what extraction measures is worth 4 to 15 MHz, and the settings checked in now are the variant that reached 75.1 MHz at the typical corner. It still has to pass the precheck and gate-level tests as the checked-in layout before `main` moves to it.

Done on 26 December, ninth round: the full 16-thread build passed the layout flow (sweep variant `t16m3`: 68.0 MHz at the typical corner) and is now the checked-in configuration; what it needed was 90 % of Metal3 offered to the global router instead of 80 %. GitHub Pages is on and the viewer job passes. The compiler's CI job and the 18-test gate-level run passed.

Done on 26 December, eighth round (while the layouts ran): the SystemVerilog compiler. `tools/mosv.py` compiles a testbench subset (delays, edge and level waits, fork with join, join_any plus disable fork, join_none, tasks, host calls) to Moirai; `tools/svcheck.py` runs source in Icarus and compiled code in the reference model and compares every pin in every cycle; `tools/svfuzz.py` does that for random programs (1,200: 758 identical, 0 mismatches). Four example programs in `sv/`, one of them also run on the RTL. Next for it: tasks and join_none in the random programs, more activity on the pins, more examples (I2C needs a pin that is both driven and read), and running every `sv/` program on the RTL.

Done on 26 December, seventh round: the 12-thread build is clean. The layout flow, the precheck and the gate-level tests all pass in CI (the viewer job needs GitHub Pages switched on by the repository owner). The controls confirmed that both the new floorplan and the padding were needed. Timing-driven placement gives 74.5 MHz at the typical corner and is now the base. Sixteen threads did not route with padded cells (4.2 m of wire); the sweep now aims at that. Work happens on the `layout` branch, pushed and checked from the session directly.

Done on 26 December, sixth round: eight layouts came back, all complete and all failed alike. The logic routes at 12, 14 and 16 threads; a few nets per run were planned across a memory, where no wire can be built, because the channel between the two stacked memories has too few tracks at its mouth. The memories now lie side by side, cells are placed with a free site on each side, and the report says pass or fail first. First measured speeds: 67.7 MHz typical and 41.7 MHz slow at 12 threads, so the slow corner does not make 60 MHz. Two of my earlier claims were wrong and are corrected in docs/LAYOUT.md: the fanout setting never had an effect, and the pre-layout slow-corner estimate was 13 ns too kind.

Done on 25 December, fifth round: the third layout run came back with its report artifact, which shows where routing fails: 86 % of 7,850 violations are in the thread family matrix and the thread timers. With the same settings the second run had got to 9, so 16 threads is on the edge here. The layout is now the 12-thread build with the planner steered off Metal2; a watchdog stops hopeless runs early; the sweep starts on every push and tries 16 and 14 threads in seven ways (docs/LAYOUT.md).

Done on 25 December, fourth round: two results came back. The layout routed down to 9 violations, all on Metal2, and sat there until the six-hour limit; the cause is probably wires crossing the memories on Metal2, which is now blocked (docs/LAYOUT.md). And CI's lockstep found a real kernel bug: an instruction that forks and ends at once woke a joining parent too early. Fixing it showed that most random programs had been compared for only a few instructions, so the generator was rebuilt and a set of aimed, planted bugs added (docs/VERIFICATION.md).

Done on 23 December, third round: read the first full layout log (docs/LAYOUT.md). The run was cancelled in detailed routing, not failed, but it carried 4,582 avoidable hold buffers and 13,690 global-routing overflows. Flow settings changed, reset synchronised, thread count and FIFO depth made build options, and a `sweep` workflow added that lays the chip out twelve ways in parallel and reports on each.

Done on 22 December, second round: trace and data memory, replay, wide I/O, full-size Ethernet receive, EEPROM emulator, quad SPI, JTAG, PS/2; receive FIFOs moved into SRAM; the two faults the first layout run and the lockstep job reported.

## Limits and risks of the final version

1. **Speed.** 60 MHz is met at the typical corner (the conditions on the bench) with 2.8 ns in hand, and missed at the slow corner (44.8 MHz, 1,909 endpoints). Similar layouts differ by several MHz, so the margin is a sample, not a constant. Flow settings do not reach 60 MHz at the slow corner; that would take a shorter execute stage in the RTL, which was not attempted. The demo board's clock is programmable, and every time in a program is a number of cycles, so a lower rate is always available.
2. **Routing has little room.** The submitted settings route clean and repeat, but 3 of 15 neighbouring 16-thread layouts over three sweeps did not (docs/LAYOUT.md). Any change to the RTL needs the sweep again; 14 threads is the fallback.
3. **The compiler is young.** The random tests cover tasks in forks, background branches, `$time` and bus pins, and run on the RTL as well; a quarter of the random programs are refused for want of registers. The seven programs in `sv/` run on the RTL. In the random tests no device answers the program; the I2C and 1-Wire examples are tested against devices that do.
4. **The time budget is easy to break.** About a dozen instructions fit in one instant across all threads. The checker reports an overrun for a given run, and the chip raises its late flag; nothing proves a program free of one.
5. **Nothing has run on hardware, and nothing will before the deadline.** There is no FPGA board. The evidence is simulation, the gate-level netlist and static timing.
6. **The host reads memory last.** While the trace writes a word in every cycle, a host read is sent the previous word again and is not told (docs/TRACE.md). Found by lockstep on 27 December; left as a documented limit, since the cure is a status bit in frozen RTL.
7. **Proofs cover the kernel's three rules, not the whole chip.** The order rule, the history and the schedule are proved for every program (formal/, 28 December). That each instruction does what the instruction set says, and that the pipeline's squash and retry keep visits in the model's order, still rest on lockstep, the planted bugs and mutation.

## Test gaps

Open at the final version, from the mutation run of 27 December (33 of 40 caught; docs/VERIFICATION.md):

- The `edge lost` status flag for drive records is not compared by lockstep and not read by any pin test
- A `pop` that waits for a host byte and joins in the same instruction is written too rarely by the generator to tell a broken one from a good one
- The comparison of the trace ring is loose across a freeze: a stale thread-start record after re-arming would not be noticed

Listed on 22 December from the first planted-bug run. The generator and the comparison were rebuilt twice since (25 and 27 December); these were not gone through again one by one:

- Wide I/O at widths 8 and 16, most significant bits first
- Catching up (`step_ok`) while another thread is ready or already fetched
- Two survivors in pipeline control (`wrong`, `joins`) that may be equivalent
- The yield of the general generator (before the rebuild of 25 December 13 % of its programs ran the full length; after it, 39 %)

Closed: `cut` and `join` in the same instruction (25 December: family programs and `tools/planted.py`); the mutation rerun on the rebuilt generator (27 December); what the chip does once it is late (27 December: the late flag is compared, and the comparison ends where the flag is owed).

Others, not done:

- Ethernet transmit from data memory, so a slow host can send a frame and FIFO depth stops mattering
- Host port at its fastest clock, with an unrelated phase
- A thread reading the trace ring while it is being written
- Full host FIFOs in the random tests
