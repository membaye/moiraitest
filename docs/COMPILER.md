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
sh sim/build.sh                             # optional (needs Verilator): the two below then run the RTL as well
python3 tools/svtest.py                     # every program in sv/: simulator, chip model, RTL
python3 tools/svfuzz.py 300                 # 300 random programs, the same three ways
```

That file compiles to 23 instructions against the 19 of the hand-written
`fw/uart.s` (the same bit loops; the extra four start the two `initial`
blocks and mask the host's byte), and passes the same test on the RTL (`uart_from_systemverilog` in
`test/test.py`). `sv/` also has an SPI controller (19 words), a pulse-width
meter that blinks a pin beside its main loop (11 words, `join_none` and
`$time`), the baud-rate race (42 words): four calls of one task in a
`fork ... join_any`, each in its own frame, the first to finish taking over;
an I2C controller (82 words) on two open-drain pins that it both drives
and reads, with a time limit written as a `fork ... join_any` between the
transfer and a delay; a WS2812 LED string driver (10 words); and a 1-Wire
controller (35 words) on one open-drain pin.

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
| `fork a(); #12 b(); #24 c(); join` (branches that begin with constant delays, none shorter than the one before) | the parent starts each branch when its delay is up, instead of starting all at once to sleep; with `#LIMIT st = 2;` as the last branch of a `join_any`, the time limit costs no thread until it expires |
| `disable fork;` | `cut` |
| a task call as a fork branch | `spin` into a frame of its own: the task's arguments and variables are that frame's registers, and the calls share one copy of the body |
| `host_get(ch, v)` `host_put(ch, v)` `host_put16(ch, v)` `host_sig(n)` `host_empty(ch)` | `pop` `push` `pushw` `sig` `jempty` |

A delay is attached to the instruction before it when that instruction can
carry one, so `tx = 0; #BIT;` is one word.

## The subset

- One module. Its ports are pins: `(* pin = N *)` gives the number, `output`
  ports are driven (0, 1, z), `input` ports are read. One time unit is one
  clock cycle.
- A pin that is both driven and read (pins 0 to 7) has two ports with the same
  number, an `output` for what the program drives and an `input` for what is
  really on the pin. `(* pin = N, open_drain *)` on the output makes a 1 let
  go of the pin instead of driving it; the loader sets the chip's open-drain
  register from it. See "The way out and back" below.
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
a `join_none` branch, `inout` ports, and reading an `output` port (a simulator
would give the variable; the chip only has the pin, and shows it late: use
the two-port form).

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
   could be above an earlier one, naming both lines. One such path was missed
   until 28 December. When the branches of a fork begin with delays the parent
   starts each as its delay comes up, so the instruction that starts one branch
   also carries the wait for the next; the check let that wait pass before it
   entered the branch, which really starts before it. A random program in CI
   wrote a pin, forked, and wrote it again at once in such a branch.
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
   cycles later (up to 16), and what the pin does is seen by the program two
   more cycles after that; a pin read at time t is read at t. A simulator has
   no such gap. So where the other side answers the program's own edges, the
   answer is that much later than simulated. An SPI controller that samples
   MISO on the rising edge it has just written reads the previous bit;
   `sv/spi.sv` samples at the end of the clock's high half instead. An I2C
   controller releases the clock and waits for the pin itself to be high
   (`scl_o = 1; wait (scl);`), which a target that stretches the clock needs
   anyway. The checker models the gap for two-port pins: in the simulator the
   program's own drive reaches its input `LAT + 4` cycles late, as on the
   chip (the test `loop_delay` measures it), so a program that forgets it fails there too.
10. **Order within an instant.** Threads that are ready at the same instant run
   lowest number first on the chip and in no promised order in Verilog. A
   program that depends on it is a race in either world.
11. **Sixteen bits.** The chip's registers are 16 bits wide. Verilog works an
   expression out as wide as its widest part, and a plain number is 32 bits
   wide: in `v = (v + 1) >> 1` the carry out of bit 15 comes back in, and
   `v + 1 == 0` is never true. Where bits above 15 could reach a result (the
   left side of `>>`, a comparison, a test for nonzero) the compiler works
   out whether the value can pass 65535 or go below zero, and if so refuses
   and says how to write it so that both agree: give the numbers a size
   (`16'd1`), or put the part in a variable first. `(v & 31) + 24` is fine
   as it stands; `(512 - v) >> 5` is not. The random programs found this one:
   two in two thousand shifted a difference. A delay or a count is taken as
   16 bits: `#(t + t/2)` wraps past 65535 on the chip and not in a simulator,
   and only one that can go below zero is refused.
12. **The time budget.** A simulator does any amount of work in no time. The
   chip runs one instruction per clock cycle, the first of an instant 3
   cycles after its time and each further one a cycle later, and all threads
   share the one processor. It keeps its promises while a pin write runs
   less than `LAT` cycles (at most 16) after its own time, a pin read or wait
   no more than 15, and nothing 31 or more; past any of these it raises its
   late flag (ISA.md, "Order and latency"). So about a dozen instructions
   fit between a thread waking and its pin write, counting every thread
   awake in that instant, and two dozen of pure arithmetic. A delay shorter
   than the backlog does not clear it: `#1` after ten instructions leaves the
   chip nine behind. The compiler cannot see this (it depends on which
   threads meet), so the checker measures it: with the RTL built, the RTL
   raises its flag; without, an estimate. A program that agrees with the
   simulator but overruns is reported with the time and the word. The cures
   are in the source: a few cycles between two pieces of work
   (`sv/autobaud.sv` waits 8 cycles before reporting), branches of a fork
   started a few cycles apart (above), a transfer's bookkeeping moved to
   where the protocol is idle (`sv/i2c.sv`). Both the autobaud race and the
   I2C controller overran as first written; the UART and SPI programs never
   did.

## How it is checked

Three things run every program: Icarus Verilog runs the source, the reference
model of the chip (`tools/golden.py`) runs the compiled code, and the RTL
(the Verilator build that `tools/lockstep.py` uses) runs the compiled code
too.

`tools/svcheck.py prog.sv stimulus.json` gives the first two the same input
waveforms and host bytes, and compares every output pin in every clock cycle
and every host record with its time stamp. The model's pins are read `LAT`
cycles later, which is how the chip presents them. Pin changes are applied
half a cycle before the cycle they belong to, all pins of a cycle at once.
The RTL is then given the pins the model saw, and is held against the model
the way the lockstep tests do it: every instruction (thread, place, a hash
of all registers and state), every pin in every cycle, every host record.

A two-port pin is a bus with a pull-up. The other end of it can be a model
written in Python (an I2C target in `tools/svtest.py`, a 1-Wire device in
`tools/devices.py`) that answers the chip
model cycle by cycle; what it did is recorded and replayed to the simulator,
so one model of the device serves both.

- `tools/svtest.py`: 28 of the 29 programs in `sv/` on 34 stimuli (the DHT22 needs a reader on its line and is run on the chip only): the autobaud
  race at four line speeds, the I2C controller writing, reading, being refused
  and timing out against a target that holds the clock, the 1-Wire controller
  reading a device's ROM and finding nobody. All the same, in all
  three, over the whole run.
- `tools/svfuzz.py`: programs written at random from the subset. The
  generator keeps to what Verilog defines: threads running side by side own
  different pins, variables and channels, and the branches of a `join_any`
  move in time steps that cannot coincide. Three in four are written to stay
  inside the time budget; the rest are left to overrun if they will, and
  must then be reported as overrunning. Results are in [VERIFICATION.md](VERIFICATION.md).
- Four deliberately wrong compilations of the UART (a delay form, a pin
  level, a push flag, a loop count) are each caught.
- Four tests in `test/test.py` run all seven compiled programs on the RTL
  through the chip's own host port, and check that the late flag stays down:
  `uart_from_systemverilog` against the same bit-level UART model as the
  hand-written program, `systemverilog_programs` with the SPI controller
  against a responding target, the LED string driver read back from its
  pulse widths, the pulse-width meter and the baud-rate race at two line
  speeds, `i2c_from_systemverilog`, the hand-written I2C controller's test
  with the compiled one in its place, and `onewire_from_systemverilog`
  against the same device model the checker uses (`tools/devices.py`).

What this does not check: programs outside what the generator writes. Half
its programs have a two-port pin, sometimes open-drain, with the other end
pulling it low at random; none has a device that answers, which only the I2C
and 1-Wire examples have.
