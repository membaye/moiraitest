# What bounds this chip, and how near it is to each bound

A protocol emulator on this board cannot be made ten times faster by design, let alone a hundred. Four things set what any chip in this slot can do: the clock, the sampling of inputs, the one port of the program memory, and the area. This page takes them in turn, says what each allows, and says where Moirai stands, with the test or the layout run that shows it. Where the chip is short of a bound, it says by how much and what it would cost to close.

What has and has not been verified is a separate question, answered in [VERIFICATION.md](VERIFICATION.md) and its last section.

## 1. The clock: a pin can change once in 16.7 ns

The demo board supplies 60 MHz. An output that comes from a flip-flop changes at most once per clock, so the shortest pulse is 16.7 ns, the fastest square wave 30 MHz, and the fastest data on one wire 60 Mbit/s. No design in this slot does better without a faster clock.

Moirai reaches all three (`an_edge_every_clock` in `test/test.py`): a pulse one cycle long, a 30 MHz square wave, and 32 data bits at one to a cycle. Every edge of every program can be placed on any cycle, because a write names its cycle and the schedule holds it until then.

A faster clock is not on offer either. The layout meets 69.3 MHz at the slow corner (1.08 V, 125 C) and 111.3 MHz at the typical one ([LAYOUT.md](LAYOUT.md)). So even on a board that could clock it faster, this logic in this process has a factor of 1.2 in hand where it must work everywhere and 1.9 on a typical bench. The 60 MHz it is given leaves 2.2 ns of 16.7 at the slow corner.

## 2. Sampling: an input is looked at once in 16.7 ns

An input is sampled once per clock. That bounds what can be received, whatever the decoder: two intervals can be told apart only if they cannot produce the same samples.

10BASE-T is the tightest case here. Its line holds a level for 50 ns or 100 ns, three samples or six. If every edge may come up to *j* early or late, a short interval is at most 50 + 2*j* long and a long one at least 100 - 2*j*. An interval of four sample periods or less never shows five samples, and one of five or more never shows four, so the two are told apart for certain while 50 + 2*j* ≤ 66.7 ns, that is *j* ≤ 8.3 ns. Beyond that there are edge positions at which a short and a long interval give the same samples.

The receiver in `fw/eth.s` loses none of 16 frames when every edge is moved by up to 8 ns at random, and most of them at 11 ns (`ethernet_10base_t`; sender 100 ppm off either way, any phase). So it works to within a third of a nanosecond of what sampling at 60 MHz allows. The 13.5 ns usually quoted for a 10BASE-T receiver (not checked against the standard here) is out of reach for any design that samples at this clock on one edge.

## 3. One instruction a clock

The program is in a single-port memory (IHP's 512 x 32 macro), so one instruction can be fetched per clock: 60 million a second, shared by all threads. Moirai executes one in every cycle in which a thread is ready, with no cycle lost to switching threads.

What matters is then how much one instruction does. Here one instruction moves a bit, shifts it into a register, runs it through the CRC, applies NRZI or bit stuffing, counts the loop and names the time of the next one. So:

| | Rate | What limits it |
|---|---|---|
| A burst from registers | 60 Mbit/s, 32 bits | the clock (section 1) |
| A stream from the data memory, one wire | 30 Mbit/s, 1024 bits tested | 19 instructions for 16 bits: they fit in 32 cycles and not in 16 |
| Quad SPI read | 40 Mbit/s on four wires, 10 MHz | the instructions of one clock period (up, read, down); 10 MHz is what is tested |
| USB full speed, UART, 10BASE-T | 12, 12 and 10 Mbit/s | their own bit rates: 5, 5 and 3 cycles to the symbol |

Twice this could be had only with two fetches per clock: a second program memory and a second execution stage. Section 5 says why that does not fit.

## 4. Answering a pin: nine cycles, where wired logic needs four

This is the one place where the chip is clearly short of what the clock allows.

An edge on a pad is known to a thread four cycles later (the pad is sampled, passes two synchronising flip-flops, and is filed in the history), and what the thread then writes appears on its pad after the latency, five cycles at the least for a reaction of two instructions. Nine cycles, 150 ns. Logic wired for one protocol, with the same two synchronising flip-flops, could answer in four.

So what has to answer an edge is slower here than in a dedicated block by a factor of two to three: the SPI target runs at 5 MHz and the flash emulator at 4 MHz, where a wired SPI target on this clock would reach 12 to 15 MHz. Protocols that are timed by their own clock (UART, USB, Ethernet, CAN) do not pay this, because their next edge is predicted and not answered.

Closing it would take a path from pins to pins that does not pass through an instruction: an output shifted by the edge itself, a shift register beside the kernel. It would bring those two rows to about 10 MHz and change nothing else, and it is logic for one family of protocols, which is what this chip set out not to have. A general cure, a waiting thread whose next instruction is already fetched, is new logic in the part of the kernel that sets the chip's speed, and section 5 applies.

## 5. The area: nothing more goes in

The slot is 8 x 4 tiles. The layout that is submitted fills 58.1 % of what the two memories leave, with 38,572 cells, and takes between 3 h 40 min and 5 h 10 min to lay out, depending on the machine the job lands on. Six hours is the limit of the job that builds the submission. What happened when the design was made larger:

| Change | Result |
|---|---|
| 16 threads in place of 14 | laid out many times: 52.7 MHz at the slow corner, 56.8 at best, whatever was asked of timing repair. On the kernel as rebuilt for speed since, the 16-thread layouts stopped in detailed routing |
| The four changes of the 29 December review together | laid out; 54.8 MHz at the slow corner, 15 paths short by 1.7 ns |
| A latency for each frame, alone (two attempts, the second with the value carried in the pipeline) | no layout finished in six hours; the second attempt, run twice, got as far as antenna repair after routing |
| The cure for the stall after lateness, alone (two attempts) | no layout finished in six hours; the second attempt, run twice, was in detailed routing both times |
| Two changes of that review that add almost nothing (a clamp on the latency, pins that reset to zero) | laid out; this is the chip submitted |

And made smaller: 13 and 12 threads give 63.6 and 64.5 MHz at the slow corner against 69.3 for 14, so threads are not what fills it. The same 14-thread design was laid out with eight neighbouring settings: seven finished, at 61.3 to 68.7 MHz, and one did not, either time it was tried ([LAYOUT.md](LAYOUT.md)). One layout is one draw, and the one submitted is the best of them.

How hard this evidence is: the four changes together are measured, and they cost 10 MHz. The two changes alone are not measured. A job that runs out of its six hours shows a layout that is slow to make, and the same layout has taken 3 h 40 min on one machine and more than five hours on another; one neighbour ran out of time once and finished the next time. So "nothing more goes in" is shown for the larger additions and only suspected for the two small ones, which is why they have been started again.

What is certain is the direction: every addition tried has made the layout slower to make or slower to run, and the chip as submitted keeps 2.2 ns at the slow corner. The limits in the README that more logic could lift (one latency for the whole chip, the stall after lateness, the reaction time of section 4) have each been weighed against that.

## What follows

- Against the clock (sections 1 and 2) the chip is at the bound: edges on any cycle, and reception that works to within a third of a nanosecond of what the sampling allows.
- Against the single fetch per clock (section 3) it is at the bound for bursts and a factor of two under it for an endless stream on one wire.
- For answering a pin (section 4) it is a factor of two to three under what wired logic would do. That is the price of doing every protocol in a program, and the place a later version should spend its area.
- More threads and more memory need area or timing that this slot and this flow do not have. A latency for each frame is the one addition still being tried (section 5).

So the factors still open are twos and threes, and each needs a larger slot or a longer flow. There is no factor of ten.
