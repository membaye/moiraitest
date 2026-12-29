# How the chip works, from a line of a program to a transistor

This page follows one small thing all the way down: the line `tx = 0; #BIT;`
of a UART transmitter, which pulls a pin low for one bit time. Each section
is one level lower than the one before it. The other pages say what the chip
does ([ISA.md](ISA.md), [TRACE.md](TRACE.md), [COMPILER.md](COMPILER.md)) and
how it is checked ([VERIFICATION.md](VERIFICATION.md)); this one says how it
is made. Names in `code` are the names in `src/`.

Contents: 1 the idea, 2 the program, 3 the instruction, 4 threads and frames,
5 time, 6 the pipeline, 7 the past, 8 the future, 9 families, 10 the bit
engine, 11 the memories, 12 the host port, 13 gates, 14 transistors, 15 the
one line again, 16 the layout.

![Block diagram of Moirai](img/architecture.svg)

## 1. The idea

A hardware engineer who needs a protocol in a testbench writes something like
this, and a simulator runs it:

```systemverilog
tx = 0; #BIT;                       // start bit
repeat (8) begin tx = d[0]; d = d >> 1; #BIT; end
tx = 1; #BIT;                       // stop bit
```

The simulator is an event kernel. It keeps a set of threads, each asleep
until a time or an edge; it wakes the earliest, lets it run until it sleeps
again, and never lets the cost of running it show in the timing. `#BIT` is
exactly one bit, however long the statements between two delays took to
execute.

Moirai is that kernel as a circuit. It has threads, each with its own clock.
A thread can wait for a time or an edge, start another thread, wait for its
children, and kill them. What it does to a pin happens at the thread's time,
not at the moment the processor got round to it. Protocols are programs for
this machine, and since the machine is the one testbench code is written for,
`tools/mosv.py` compiles a subset of SystemVerilog to it directly.

Two tricks make "the thread's time" real in hardware:

- **Outputs go into the future.** A write to a pin at logical time t is put in
  a schedule and comes out of the pin at t + LAT, where LAT is a setting of up
  to 16 clock cycles. The processor has LAT cycles to get round to it.
- **Inputs come from the past.** The chip keeps the last 16 cycles of every
  pin. A thread whose time is t reads the pins as they were at t, even if the
  processor runs it a few cycles later.

So every thread lives a little in the past, and as long as it is not more
than LAT behind, nothing outside the chip can tell when its instructions
really ran.

## 2. The program

The compiler turns the first line into one instruction, and so would a
person:

```
        pin  tx=0        #r7        // drive pin tx low; then move this thread's time on by r7
```

`r7` holds the bit time, 521 clock cycles for 115,200 baud at 60 MHz. The
whole transmitter is seven of the 19 words of `fw/uart.s`; the byte loop is a
single instruction that repeats itself:

```
        setn 8                      // loop counter
        out  tx, r0      #r7  loop0 // shift a bit of r0 out to tx, wait a bit time, eight times
```

The assembler (`tools/moasm.py`) makes 32-bit words of these. The host loads
them into the program memory through the SPI port and starts a thread at the
first one.

## 3. The instruction

Every instruction is 32 bits, and every instruction has two halves: an
**effect**, which happens at the thread's time, and an **advance**, which
moves the thread's time.

| bits 31:28 | 27:25 | 24:18 | 17:0 |
|---|---|---|---|
| operation, one of 16 | how to advance | argument of the advance | operands |

For `pin tx=0 #r7`: the operation is 0 (`pin`); the advance mode is 1, "add a
register"; the argument names r7; the operands name the pin and the level.
The eight advance modes are: stay in this instant, add a constant, add a
register (whole, half, a quarter, one and a half), wait for a rising, falling
or any edge on a pin, wait for a level, and the two that end an instant for
good: finish, and wait for all children.

Because the wait is part of the instruction, the common thing, "do this, then
wait", is one word and one clock cycle. The processor never executes a wait
loop. A thread that is waiting costs nothing.

The decode is plain combinational logic on the instruction register `ir`
(`op`, `am`, `aa` and a handful of `is_...` wires at "decode" in
`moirai_core.v`). There is no microcode.

## 4. Threads and frames

A thread is not much:

| per thread | bits | |
|---|---|---|
| `st` | 3 | free, ready, waiting for a time, an edge, a host byte, or its children |
| `pc` | 9 | the next instruction |
| `tm` | 16 | its logical time |
| `cnt`, `tf` | 5, 1 | loop counter, and the T flag that tests set and branches read |
| `fr` | 2 | which frame it works in |
| `anc`, `par` | 14, 4 | its ancestors as a bit per thread, and its parent |
| `wm`, `wp` | 3, 5 | what it is waiting for, and on which pin or channel |

That is 62 bits, in flip-flops, fourteen times. The number of threads is a
build option (9 to 16). The chip has fourteen: the largest build that meets
the 60 MHz clock at the slow corner as well (docs/LAYOUT.md).

The registers are not per thread. They are in four **frames**. A frame has
eight 16-bit registers and the state of the bit engine (section 10): a CRC
register and its polynomial, a run-length monitor, an NRZI line state, a pin
offset `pinx` and a data memory pointer. A thread names its frame; `g0`-`g7`
are always frame 0's registers. Threads that work together share a frame and
so share registers, which is how a parent hands a value to a child. The same
program started in two frames, with two pin offsets, is two independent
instances: two UARTs, or two CAN nodes that arbitrate against each other
(`fw/can.s`). Host channel numbers are offset by the frame for the same
reason.

The register file `rf` is 32 words of 16 bits in flip-flops, read by two
ports (`va`, `vb`) and written by one.

## 5. Time

`now` is a 16-bit counter of clock cycles. A thread's `tm` is where that
thread has got to. The difference, `lag = now - tm` at the moment an
instruction of the thread executes, is how far behind the processor is
running it. A thread that wakes at t can be picked from cycle t + 1 and its
first instruction executes at lag 3; each further instruction in the same
instant is one cycle later.

Three limits follow, and the chip raises its late flag when one is passed:

- a pin write must execute at lag less than LAT, or it has missed its place
  in the schedule;
- a pin read or wait must execute at lag 15 or less (16 for an edge), or the
  history no longer reaches back to its time;
- nothing may execute at lag 31 or more, because the thread pick below
  compares ages in five bits.

While the flag is down, what the chip does at its pins is exactly what an
ideal machine would do that runs every thread in no time at all. That ideal
machine is `tools/golden.py`, 250 lines of Python, and the lockstep test
holds the RTL to it instruction by instruction.

## 6. The pipeline

One processor serves all threads, three stages deep:

```
 F  pick a thread, or predict the running one's next pc; give the address to the program SRAM
 D  the instruction is on the SRAM's output; peek at it to steer F
 X  execute, from registers: pin, time, family, everything
```

**Pick** ("thread pick" in `moirai_core.v`). Among the threads that are
ready, take the one that has waited longest; among equals, the lowest number.
"Waited longest" is the five-bit difference `now[4:0] - tm[4:0]`. This is the
order rule of the machine: by time, then by thread number. It is one
comparison tree over the fourteen threads, four levels deep.

**Run on.** A thread whose instruction does not advance time continues in the
same instant, so F does not pick again: it follows the running thread. The
peek in D (`q_next`) predicts where: the next word, the target of an
unconditional or backward branch, or the same word again for a loop. If X
finds the guess wrong, the younger instruction is dropped and the right one
fetched (`wrong`), at a cost of one cycle.

**Squash** (`redo`). When X does something that could change who should run
next (it forks, kills, ends, or steps to a time that is still in the future),
whatever F and D hold is thrown away and F picks afresh. Nothing can
therefore run ahead of a thread that should have gone first.

**Whose latency.** The latency a write is held to is the host's, unless the
program has said `lat` for its frame: four more five-bit registers and a
multiplexer in front of the comparison with the lag. The host port takes 1 to
16 and clamps anything else, and a frame's own is clamped the same way, so
the sixteen slots are never asked for a seventeenth; a kill gives every frame
the host's again.

**Catching up** (`step_ok`). A thread that steps to a time already in the
past, when nobody else is ready, is by definition next, and runs on without a
gap. This is what lets a thread that fell behind catch up at one instruction
per cycle. It holds for a delay written as a number and for an edge found in
the history. After a delay taken from a register the thread is put away and
chosen again, three cycles later at the earliest: a loop that must run at a
few cycles to the bit writes its delays as numbers (`fw/spi_fast.s`,
`fw/qspi.s`), and one that cannot (the USB device's `#r7 sync`) has exactly
as many cycles as it needs.

**Retry.** An instruction that needs the data memory or the trace port while
it is busy has no effect and is fetched again. Its thread keeps the pipeline,
so no logical time passes and nothing overtakes it.

For `pin tx=0 #r7`: in X the effect is a write to the schedule (section 8)
and the advance is `nt = xt + r7`. The thread's `tm` becomes `nt`, its state
becomes "waiting for a time", and 521 cycles later a comparator makes it
ready again.

## 7. The past

`hist` is a shift register of 17 words of 32 bits: all pins, once per clock,
for the last 16 cycles and one more to see an edge. `hist[k]` is the pins as
they were at `now - k`. Pins pass two flip-flops first (`s1`, `s2` in
`project.v`), as any asynchronous input must.

- A read at lag L takes `hist[L]`: one 17-way multiplexer per pin read.
- A wait for an edge first looks back (`hist_blk`): is there, between the
  thread's time and now, a place where the pin did what is awaited? If so the
  thread's time becomes that moment and it carries on without ever sleeping.
  If not, the thread sleeps, and a small always-on comparison of `hist[0]`
  and `hist[1]` per thread wakes it in the cycle the edge arrives.

This is why a UART receiver that is running its eleventh instruction of the
instant still starts its bit timer at the true edge.

## 8. The future

`fut` is the schedule: 16 slots, one per clock cycle to come, each holding two
bits for each of 24 pins (16 real, 8 ends of internal wires).

| code | meaning |
|---|---|
| 0 | nothing |
| 1 | release the pin |
| 2 | drive high |
| 3 | drive low |

A write at thread time t goes to slot `(t + LAT) mod 16`. Several writes to
the same pin in the same slot merge by taking the larger code (`wmerge`), so
low beats high beats release, and the order in which threads happened to
execute makes no difference. Every cycle the slot for `now` is applied to the
pin registers `pin_o` and `pin_oe` and cleared for reuse.

Open-drain is one bit per pin in a host register: with it set, "drive high"
turns the driver off. Pins 16 to 23 are the two ends of four wires inside the
chip, wired-AND, on which two programs can talk to each other with no pins at
all (`fw/on_wires.s` moves any program onto them; the self-test runs the I2C
controller against the I2C target this way).

For `pin tx=0`: code 3 for pin `tx`, in slot `(t + LAT) mod 16`. LAT cycles
after t the slot comes round and `pin_o[tx]` goes to 0 and `pin_oe[tx]` to 1.

## 9. Families

`spin` starts a thread in the lowest free slot, at the same instant, as a
child. Each thread carries its ancestors as a bit per thread (`anc`), copied from
the parent with the parent's own bit added. With that:

- `cut` kills every thread that has me among its ancestors: one AND per
  thread, all in one cycle, however deep the family (`victims`).
- `usurp` kills my parent and its other descendants and continues in the
  parent's place. A race is two children that each end in `usurp`: the first
  to get there wins and the loser is gone in the same cycle.
- `join` sleeps until no descendant is left. An ending thread wakes a waiting
  ancestor if it was the last (`jwake`).

Killing is exact in time. A killed thread's writes that are already in the
schedule stay; nothing it would have done after the kill happens.

## 10. The bit engine

Serial protocols repeat the same few operations on every bit, so `out` and
`in` do them in the same cycle as the shift, selected by flags:

- shift a register left or right by one; with `loop0` and the loop counter,
  a whole byte is one instruction;
- feed the bit to the frame's CRC register (`crc`, any polynomial up to 32
  bits, set by the program), and `outc`/`inc` send or check the CRC itself;
- count equal bits in a row (`run`), so that `jrun 5` or `jrun 6h` is the
  whole of CAN's or USB's stuffing rule, and `outs` sends the stuff bit;
- NRZI: send or receive a change instead of a level (`line`);
- `pair`: drive the complement on the neighbouring pin, or read both and
  report when they are equal (USB's SE0).

`outw` and `inw` do 2, 4, 8 or 16 pins at once, for quad SPI and parallel
buses. Everything else is an ordinary small ALU (`add sub and or xor shl
shr`, compare, parity) and branches.

## 11. The memories

Two SRAM macros from the IHP kit, each 512 words of 32 bits, synchronous
(address in one cycle, data in the next).

**Program memory.** 512 instructions. F gives it the address, D sees the
word. The host writes it through the SPI port.

**Trace and data memory** (`moirai_tape.v`). One SRAM with three uses:

- a ring of 32-bit records `{kind, time, data}`: edges on the pins, changes
  in what the chip drives, thread starts, and whatever threads `push`. A
  thread's record carries the thread's time, so the stamp is when the thing
  happened. This is the path for received data (a UART byte is a record) and
  at the same time a logic analyser a thread can trigger and freeze;
- data memory for threads, 16 bits at a time (`seek`, `tget`, `tput`), behind
  a one-word cache so that a hit costs no time. This is what holds the
  contents of the emulated EEPROM, a received Ethernet frame, a CAN frame
  waiting to be sent again;
- plain word access for the host.

Bytes from the host to threads go through four small FIFOs, one per channel
(`moirai_fifo.v`); `pop` takes one, and sleeps if there is none.

## 12. The host port

An SPI target (`moirai_host.v`): the first byte is a direction bit and a
7-bit address, then data. It loads programs, starts and kills threads, sets
the latency and the open-drain mask, fills the FIFOs, reads the flags and the
trace. The table of addresses is in [info.md](info.md). SPI was chosen
because any microcontroller has it and because, at one eighth of the clock or
slower, its three inputs need nothing but the two flip-flops every input pin
gets.

## 13. Gates

Synthesis (Yosys, with ABC run from `src/synth_d4n.abc`) turns the RTL into
cells of IHP's `sg13cmos5l` standard-cell library. The flow's own netlist of
the 14-thread build has 29,604 cells and about 304,000 transistors before
layout, and 39,865 cells once it has added buffers and a clock tree. The
commonest:

| cell | count | transistors each | |
|---|---|---|---|
| `dfrbpq_1` | 4,124 | 32 | flip-flop with reset: 43 % of the logic's transistors |
| `nor2_1` | 3,419 | 4 | |
| `o21ai_1` | 3,279 | 6 | not((a or b) and c) |
| `a22oi_1` | 3,190 | 8 | not((a and b) or (c and d)): one leg of a multiplexer |
| `nand2_1` | 3,039 | 4 | |
| `a21oi_1` | 2,203 | 6 | |
| `mux2_1` | 1,869 | 12 | |
| `inv_1` | 1,036 | 2 | |

That so much of it is `a22oi` says what the logic mostly does: choose. Which
thread, which frame, which register, which of 17 moments of the past, which
of 16 slots of the future.

The schedule's merge is a good example of what a line of RTL becomes. One
pin's two bits in one slot, `y = (a > b) ? a : b`, synthesised on its own,
is five cells:

```
  n0 = nand2b(a1, b1)         // not(not a1 and b1)
  n1 = nand2b(b1, a1)         // not(not b1 and a1)
  n2 = a22oi(a0, n0, n1, b0)  // not((a0 and n0) or (n1 and b0))
  y0 = inv(n2)
  y1 = or2(a1, b1)
```

The high bit of the larger is the OR of the high bits. The low bit is a's if
a's high bit is not the smaller, or b's if b's is not. In the chip the
synthesiser merges this with its neighbours (the slot decode, the clear), so
the cells are not found one for one, but this is the size of it: about five
cells for each of 24 pins in each of 16 slots, plus two flip-flops.

A flip-flop is one cell, `dfrbpq_1`, with an asynchronous reset. Every bit
of state in sections 4 to 9 is one: 1,024 for the threads, 512 for the
registers, 544 for the past, 768 for the future, and the rest in the bit
engine, the trace logic and the host port.

## 14. Transistors

The cells are CMOS in IHP's 130 nm process, at 1.2 V. A cell is a row of
PMOS transistors next to the supply rail and a row of NMOS next to ground,
3.78 um from rail to rail. These netlists are from the kit
(`sg13cmos5l_stdcell.cdl`); widths in micrometres, all gates 0.13 um long.

**Inverter**, 2 transistors. The input is on both gates. Low input: the PMOS
conducts, the output is pulled to VDD. High input: the NMOS conducts, the
output is pulled to ground. Never both, so no current flows except while
switching.

```
  MP0  Y A VDD   pmos w=1.12
  MN0  Y A VSS   nmos w=0.74
```

The PMOS is wider because holes move about half as easily as electrons; the
widths make rising and falling edges about equally fast.

**NAND2**, 4 transistors. Two NMOS in series to ground: the output is low
only if both inputs are high. Two PMOS in parallel to VDD: the output is high
if either is low.

```
  MP0  Y A VDD   pmos w=1.12        MN0  Y    A net1  nmos w=0.74
  MP1  Y B VDD   pmos w=1.12        MN1  net1 B VSS   nmos w=0.74
```

Every other gate is the same idea: a pull-down network of NMOS that conducts
when the output should be 0, and the mirror-image pull-up of PMOS. The
`a22oi` in the merge above is 8 transistors, `nand2b` and `or2` are 6 each
(a NAND or NOR with an inverter), so one pin's merge in one slot is 28
transistors.

**Flip-flop**, 32 transistors (`dfrbpq_1`). Two latches in a row. Each latch
is a loop of two inverting stages that holds a bit, with a switch in front.
Two inverters make `clkneg` and `clkpos` from the clock. While the clock is
low the first latch is open and follows D and the second is closed and holds
Q; at the rising edge the first closes, keeping what D was at that instant,
and the second opens and passes it to Q. The reset input is a transistor in
each loop that forces it to 0. This is the only place in the logic where a
value is kept, and the reason everything in the chip happens on clock edges.

**Memory cell**, 6 transistors, from the SRAM's own netlist
(`RM_IHPSG13_1P_512x32_c2_bm_bist.cdl`):

```
  MP0  NC NT VDD  pmos w=0.15       MN0  NC NT VSS      nmos w=0.30
  MP1  NT NC VDD  pmos w=0.15       MN1  NT NC VSS      nmos w=0.30
  MN2  BLT word-line NT  nmos w=0.30
  MN3  NC  word-line BLC nmos w=0.30
```

Two inverters in a loop (the first four) hold the bit as NT and its
complement NC. Two access transistors connect the pair to the two bit lines
when the word line of the row is high. To read, both bit lines are precharged
and the cell pulls one of them slightly low; a sense amplifier at the foot of
the column turns the small difference into a full level. To write, the
column driver forces the bit lines and overpowers the little inverters, which
is why their PMOS are the narrowest transistors on the chip. One memory is
512 x 32 x 6 = 98,304 of these transistors, plus decoders, drivers and
amplifiers; the same bits in flip-flops would take five times the
transistors and far more than five times the area.

## 15. The one line again

`tx = 0; #BIT;` at thread time t, bottom to top:

1. The thread's timer comparison found `tm == now` some cycles ago and set
   its state to ready. In F the pick tree chooses it and drives its `pc` onto
   the program SRAM's address pins.
2. In the SRAM the row decoder raises one of 512 word lines. Thirty-two
   columns of 6-transistor cells each pull one of their bit lines down; 32
   sense amplifiers resolve them. In D the word `pin tx=0 #r7` is on the
   SRAM's outputs, and the peek logic sees that it advances time, so F is
   told to pick someone else next.
3. At the next clock edge 32 flip-flops (`ir`) take the word. In X, NAND and
   NOR gates decode `op == pin`; a multiplexer of the register file reads r7;
   an adder forms `xt + r7`; a subtractor forms `lag = now - xt`, and a
   comparator checks it against LAT.
4. `wcode` forms code 3 for pin `tx`. The slot number `(xt + LAT) mod 16`
   selects one of 16 slots, and in that slot the five merge gates of that pin
   combine the code with whatever another thread may have put there.
5. At the clock edge two flip-flops of `fut` take the merged code, sixteen
   flip-flops of `tm` take the new time, and the thread's state becomes
   "waiting for a time". The processor has spent one cycle on this thread and
   will not look at it again for 521.
6. LAT cycles after t, `now` points at that slot. Its code 3 sets `pin_o[tx]`
   to 0 and `pin_oe[tx]` to 1, two more flip-flops. The pad driver, a large
   inverter chain in the Tiny Tapeout frame, pulls the pin low.
7. 521 cycles after t the same happens for the next line, which is why the
   start bit is 521 cycles long to the cycle, whatever else the chip was
   doing.

## 16. The layout

![Floorplan, to scale](img/floorplan.svg)

The chip is 1,724 x 711 um, eight by four Tiny Tapeout tiles. The two
memories sit side by side on the bottom edge, pins upward, and the logic
fills the rest: 39,865 cells after the flow has added its buffers, 58 % of
the area outside the memories. Signals have three metal layers, of which one
runs horizontally, and that one layer is what limited the design until the
memories were moved (LAYOUT.md has the story of every run).

On the routed layout with extracted wires the clock can run at 106.1 MHz at
the typical corner (1.2 V, 25 C) and 65.3 MHz at the slow one (1.08 V,
125 C); the board's clock is 60 MHz. The slowest paths are in X: from the
threads' states and the instruction register, through the decision whether
the thread runs on, to the working copy of the thread in X and to the
address of the next fetch. That is the loop every single-cycle processor
has, and it is as deep as the stage. Two things keep it from being deeper
than it need be. In the RTL, the two decisions that are known late in the
cycle (does the instruction take effect, is its thread put away) do not
enable flip-flops: registers decide which thread and which register a
result goes to, and the late decision only chooses between the new value and
the old one. And synthesis restructures the logic for depth, which the
recipe for area does not. Since every time in a program is a number of
clock cycles, a slower clock slows
everything in proportion and breaks nothing.
