# Verilog in, protocol out

`tools/mosv.py` compiles procedural SystemVerilog, the kind written in a
testbench, into a Moirai program. The source is not a dialect: the same file
runs unchanged in a simulator, and `tools/svcheck.py` uses that to check the
compiler, pin for pin.

It works because the chip already is what a Verilog simulator's scheduler is:
threads with their own time, waits for delays, edges and levels, `fork`,
`join`, `disable`. The compiler mostly has to pick registers.

```systemverilog
module uart ((* pin = 8 *) output logic tx, (* pin = 8 *) input logic rx);
  import moirai::*;
  localparam int BIT = 521;                          // 115200 baud at 60 MHz
  logic [15:0] b, d;

  initial begin                                      // transmitter
    tx = 1;
    forever begin
      host_get(0, b);
      tx = 0; #BIT;
      repeat (8) begin tx = b[0]; b = b >> 1; #BIT; end
      tx = 1; #BIT;
    end
  end

  initial forever begin                              // receiver
    wait (rx);
    @(negedge rx);
    #(BIT + BIT/2);
    repeat (8) begin d = {rx, d[15:1]}; #BIT; end
    if (rx) host_put(0, d >> 8);
    else host_sig(1);
  end
endmodule
```

```
python3 tools/mosv.py sv/uart.sv            # 23 words; the listing names the source line of every instruction
python3 tools/svtest.py                     # every program in sv/ against Icarus Verilog
python3 tools/svfuzz.py 300                 # 300 random programs against Icarus Verilog
```

That file compiles to the same 23 instructions as the hand-written
`fw/uart.s`, and passes the same test on the RTL (`uart_from_systemverilog` in
`test/test.py`). `sv/` also has an SPI controller (19 words), a pulse-width
meter that blinks a pin beside its main loop (11 words, `join_none` and
`$time`), and the baud-rate race (41 words): four calls of one task in a
`fork ... join_any`, each in its own frame, the first to finish taking over.

## What maps to what

| SystemVerilog | Moirai |
|---|---|
| `#n` `#(expr)` | the advance `#n` or `#rN`; `v/2`, `v/4`, `v*3/2` and `v + v/2` use the chip's own forms |
| `@(posedge p)` `@(negedge p)` `@(p)` | `@pos` `@neg` `@any` |
| `wait (p)` `wait (!p)` | `@hi` `@lo` |
| `p = 0;` `p = 1;` `p = 'z;` | `pin`; two in a row share one instruction |
| `p = v[0]; v = v >> 1;` and `p = v[15]; v = v << 1;` | one `out` |
| `v = {p, v[15:1]};` and `v = {v[14:0], p};` | one `in` |
| `repeat (n)` with a body of up to four instructions | `setn` and the loop bit, no register |
| any other `repeat`, `while`, `forever`, `if` / `else`, `&&`, `\|\|`, `!` | a register and `djnz`, or branches |
| `fork ... join` | `spin` each branch, then `join` |
| `fork ... join_any` `disable fork;` | `spin` each branch; each ends in `usurp`: the first to finish stops the others and carries on as the parent |
| `fork ... join_none` | `spin` |
| `disable fork;` | `cut` |
| a task call as a fork branch | `spin` into a frame of its own: the task's arguments and variables are that frame's registers, and the calls share one copy of the body |
| `host_get(ch, v)` `host_put(ch, v)` `host_put16(ch, v)` `host_sig(n)` `host_empty(ch)` | `pop` `push` `pushw` `sig` `jempty` |

A delay is attached to the instruction before it when that instruction can
carry one, so `tx = 0; #BIT;` is one word.

## The subset

- One module. Its ports are pins: `(* pin = N *)` gives the number, `output`
  ports are driven (0, 1, z), `input` ports are read. One time unit is one
  clock cycle.
- Variables are `logic [15:0]`, at module level or in a block; arithmetic
  wraps at 16 bits and comparisons are unsigned. Operators: `+ - & | ^ ~`,
  shifts by a constant, bit and part selects with constant positions,
  `== != < <= > >=`, `&& || !`, and `$time`.
- `localparam`s are constants (`-D NAME=VALUE` overrides one).
- Statements: assignment (also `+=` and friends, `++`, `--`), `if`, `while`,
  `forever`, `repeat`, `begin`/`end`, the delays and waits above, `fork` with
  its three joins, `disable fork`, calls of tasks (inputs only; inlined) and
  the `host_` calls. `$display` compiles to nothing, `$finish` ends the thread.
- `sv/moirai.svh` is the simulation side of the `host_` calls: a package with
  byte queues and a log.

Not in it: `always` blocks, nonblocking assignment, more than one module,
functions, arrays, `for` loops, multiplication and division by anything but a
constant folded at compile time, `case`, named events, `join_any` without
`disable fork`, `join_none` inside a loop, a plain `join` in a thread that has
a `join_none` branch, and reading back a pin the program
itself drives (the chip would show it `LAT` cycles late).

## Registers

There are eight register numbers. Module and block variables take frame 0's
(`g7` downward), so every thread sees them. Task arguments, up to two long
delays, loop counters and values being worked out take the running frame's
(`r0` upward). Two threads get the same number for a counter or a value only
when they cannot disturb each other: a thread waiting at a join and its
branches, branches of forks that follow one another, threads in different
frames. A long delay that finds no register is waited out in steps of 127.
When even that is not enough the compiler says which registers are held and
by what.

## Where the chip and Verilog differ, and what the compiler does

The random tests found each of these.

1. **A pin given two levels in one instant.** Verilog keeps the last one. The
   chip puts both in the same slot of its schedule and the lower level wins
   (0 under 1 under z). In a straight run of code the compiler drops the
   earlier write. Otherwise it follows every path from one passing of time to
   the next, through forks and joins, and refuses the program if a later level
   could be above an earlier one, naming both lines.
2. **A thread that reads a pin in the very cycle it changes, having arrived
   there by a delay.** Verilog leaves the order open. The chip always sees the
   new level. Nothing to compile differently; the checker counts such reads
   and reports a difference in a run that has one as ambiguous.
3. **Frames.** The winner of a `join_any` between task calls carries on in the
   frame it ran in, where channel numbers and registers are its own. The
   compiler puts it back in frame 0. Inside a task branch the chip adds the
   frame to every host channel number; the compiler takes it off again, and
   then cannot share one copy of the body between the calls.
4. **`host_get`.** The chip's `pop` leaves the byte in both halves of the
   register; the compiler masks it to the low byte, as the simulation does.
5. **Shifts.** The chip uses four bits of a shift distance, so only constant
   distances are compiled, and one of 16 or more gives 0.
6. **Variables start at 0 on the chip model and at x in a simulator.** Give
   them a value before use; a declaration with `= value` compiles to a load.
7. **A delay that is zero at run time** is treated as time passing when the
   compiler checks point 1.
8. **`join` after `join_none`.** The chip's `join` waits for every thread the
   waiting one has started, a `join_none` branch included; Verilog's waits
   for its own branches only. There is no exact way round it on the chip, so
   the compiler refuses a plain `join` in a thread that has a `join_none`
   branch, and says to give that branch an `initial` block of its own.
9. **The way out and back.** On the chip a pin written at time t changes `LAT`
   cycles later (8 to 16), while a pin read at time t is read at t. A simulator
   has no such gap. For a protocol where the other side answers the program's
   own edges, the answer is `LAT` cycles later than simulated: an SPI
   controller that samples MISO on the rising edge it has just written reads
   the previous bit. `sv/spi.sv` samples at the end of the clock's high half
   instead. The checker does not catch this (its inputs are fixed waveforms);
   the RTL test with a responding SPI target did.
10. **Order within an instant.** Threads that are ready at the same instant run
   lowest number first on the chip and in no promised order in Verilog. A
   program that depends on it is a race in either world.

## How it is checked

`tools/svcheck.py prog.sv stimulus.json` runs the source in Icarus Verilog and
the compiled program in the reference model of the chip, with the same input
waveforms and host bytes, and compares every output pin in every clock cycle
and every host record with its time stamp. The model's pins are read `LAT`
cycles later, which is how the chip presents them. Pin changes are applied
half a cycle before the cycle they belong to, all pins of a cycle at once.

- `tools/svtest.py`: the four programs in `sv/` on eight stimuli, the
  autobaud race at four line speeds. All the same.
- `tools/svfuzz.py`: programs written at random from the subset. The
  generator keeps to what Verilog defines: threads running side by side own
  different pins, variables and channels, and the branches of a `join_any`
  move in time steps that cannot coincide. Results are in
  [VERIFICATION.md](VERIFICATION.md).
- Four deliberately wrong compilations of the UART (a delay form, a pin
  level, a push flag, a loop count) are each caught.
- Two RTL tests run all four compiled programs on the chip's RTL:
  `uart_from_systemverilog` against the same bit-level UART model as the
  hand-written program, and `systemverilog_programs` with the SPI controller
  against a responding target, the pulse-width meter, and the baud-rate race
  at two line speeds.

What this does not check: programs outside what the generator writes. The chip model stands in for
the chip here; that the RTL equals the model is what the lockstep tests are
for.
