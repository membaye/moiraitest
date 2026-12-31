# How Moirai is verified

The claim to check is unusual, so the method is too. The claim: **when and in what order threads are issued cannot be seen from outside.** A program's pins, its records and its memory depend on the program and its inputs, and on nothing else.

## 1. Lockstep against a machine that has no scheduling

`tools/golden.py` is the reference. It is deliberately not a model of the chip. It has no pipeline, no history buffer, no output schedule and no lag: at each instant it runs every thread whose time has come, lowest number first, until that thread moves on. It is about 250 lines.

`tools/lockstep.py` makes random programs out of every instruction, runs them on the RTL (Verilator) and on the model with the same pin stimulus, and compares:

- **the pins, every cycle**, both level and direction;
- **every instruction executed**: which thread, at which pc, at what logical time, with which flag and loop count, and a hash of every register, CRC and pointer as it stood just before. A wrong result anywhere in the datapath shows at the very next instruction;
- **every record a thread writes**, with its time stamp, in order;
- **every store to data memory** in order, and then the memory itself;
- for half of the cases, **the contents of the trace ring**: the pin edges it should have seen from the stimulus, the drive changes the model says the chip made, the thread starts and the thread records, each with its full 40-bit time.

The comparison stops where the chip owes its late flag, since from there on it does not promise exact timing. That is one of three things: a pin write that runs `LAT` or more cycles after its own time, a pin read or wait that reaches past the 16-cycle history, or any instruction that runs 31 or more cycles behind. Falling behind is itself checked: the late flag must go up at exactly these, and must not go up otherwise; no instruction may run ahead of its own time; none may be retried without end.

Until 27 December the comparison stopped earlier, at the first instruction of any kind that ran `LAT` cycles behind, and the flag covered only the first two cases. Running compiled SystemVerilog on the RTL (section 7) made the gap between those two rules matter: most programs do some arithmetic a little late without touching a pin, and it was not known whether the chip then still matched the model. Letting the comparison run on showed where it stops matching, in the first program tried: sixteen threads forked in one instant, and a thread that was 32 cycles behind lost its turn to a later one. The thread pick compares ages in five bits. Up to 30 cycles behind, 6,000 programs matched; so the rule became "31 or more is late", the RTL raises the flag for it (one line), and the comparison now runs to there. The same 20,000 programs give twice as many instructions compared as before (1.8 million), because they are no longer cut off at the first harmless delay. The run of record on the RTL of 27 December was 100,000 programs: 9.1 million instructions, 91 million cycles, 4.0 million trace records, all equal. On the RTL as it stands (28 December: the delay that follows a line, the new host port, 14 threads) it is again 100,000 programs: 8.5 million instructions, 76 million cycles of pins, 5.3 million trace records, all equal.

The simulation also checks two invariants on every cycle: the word the host port holds ready, and the word in the thread's memory cache, must equal what is in the memory behind them. A third: the word the host asks for must be fetched within 100 cycles in which the memory port was free for it.

Cases start from random register, CRC and polynomial contents, and with the clock near 2^12, 2^16 and beyond, so that time stamps cross their wrap points. The host port reads memory at random moments during every case to keep the memory port contended.

A failure prints the case's name, such as `51702992285/10060`; `python3 tools/lockstep.py one 51702992285/10060` reruns that case and lists its program. (A name gives the same case only with the generator of the same commit.)

The thread count is a build option, and the model takes the same number: `MOIRAI_NT=16 sh sim/build.sh`, then `MOIRAI_NT=16 python3 tools/lockstep.py 20000`. With fewer than 16 threads the tree that picks the next thread is no longer balanced, and a tree that simply numbers its leaves left to right breaks the order rule: such a build fails within the first dozen random programs, with thread 4 run ahead of thread 0 at the same instant. The leaves are dealt so that the rule holds for any count. CI runs the lockstep on every push at 14 threads, which is the chip, at 16 and at 12.

This found real bugs in this round of work, each of which no directed test would have looked for:

| Found by | Bug |
|---|---|
| ring comparison, clock near 2^16 | a drive record stamped three cycles ahead got the previous epoch when it should have got the next |
| record order | after a retried instruction, a different thread's instruction at the same pc was accepted as the retry's refetch, and two threads swapped places |
| earlier rounds | a join that missed a child forked by the same instruction; an overrun noticed a cycle late by the test itself |
| CI, 25 December, case 51702992285/10060 | a thread that forked a child and ended in the same instruction woke its joining parent, although the new child was that parent's descendant. Reading the fix back found the mirror image: an end that also cut the joiner's last other descendants left the joiner asleep for good |

### What the 25 December bug said about the test

That bug had been in the kernel since families were written and survived more than 200,000 random programs, on this machine and in CI, before a fresh CI seed met it. Two things were wrong with the test, and the second was the worse one.

- **The combination was rare.** It needs a thread joining on its family while a descendant executes a fork and an end as one instruction. The generator picked each ingredient with a few per cent probability and independently.
- **Most programs were barely compared.** The comparison stops when the chip falls further behind than the configured latency, because from then on lateness is the program's fault. The generator started every thread at the same instant and used latencies down to 5 cycles, so 81 % of programs were over within 30 cycles and the average program had 9 instructions compared. "20,000 programs" sounded like more than it was.

Changed since:

- The starting forks are spread out (one case in five keeps the pile-up, since lateness needs testing too), short latencies are rarer and fewer instructions take zero time. A general program now has about 43 instructions compared instead of 9, and 39 % run the full 1,500 cycles instead of 13 %.
- Three programs in ten are **family programs**, of two kinds (`fam_prog`, `ladder_prog` in `tools/lockstep.py`): a soup of forks, cuts, usurps, joins and ends, each also fused with a wait, a join or an end in one instruction; and fork chains several levels deep whose last link cuts and usurps its way back up, which makes a double usurp, a usurper with children and a reused slot ordinary events. They average 80 instructions compared.
- About two in ten are **line programs** (`sync_prog`, `line_pins`, added 28 December with the delay that follows a line): one to three receivers that load a bit time and then sample, branch and wait in a loop on pins 0 to 3, 8, 9, 24 and 26, while those pins carry bit streams with a bit time of 3 to 9 cycles, edges a cycle early or late now and then, and both lines of a pair low here and there. In the general programs such a delay almost never finds an edge in its window; in these, nearly half do. In 6,000 programs on 28 December: 21,408 `sync` delays, 9,283 of them re-centred on an edge, none different from the model.
- On 28 December CI's 20,000 programs found, in program 1,375, that chip and model disagreed about the instant of reset itself: the chip's history starts empty, so there every pin reads 0, while the model had the four internal wires high already. No instruction could see that instant until the `sync` delay, which looks back, arrived the same day; a thread started within nine cycles of reset did. The model was wrong and was corrected. (The 6,000 programs run before the push had not hit it.)
- The fork-failed flag, which is a pulse the host port latches, was not observed at all. The simulation now counts its pulses against the failed forks.
- `tools/planted.py` plants aimed bugs, one at a time (18 until 27 December, 28 since the `sync` delay and pins 24 and 26 came): 17 in the family logic, the two halves of this one among them, and the removal of the rule that a thread 31 cycles behind raises the late flag. Lockstep catches all of them (28 of 28, rerun on 28 December on the present RTL), each within 400 random programs; the ten aimed at the `sync` delay and the two new pins after 3 to 75. A further entry is listed that cannot change behaviour, with the reason, and is missed as expected.

### 27 December, evening: a limit the test had stated wrongly

The CI run of the last documentation commit failed at 12 threads, in case `52155573346/9769`, on the third invariant, which then read "the host's word is fetched within 100 cycles". Nothing in the RTL had changed; the seed was new. The program was far behind its own time and wrote a thread record and a drive record in turn. The first is stamped with the thread's time and the second with the present, the two lay in different epochs, so every record needed an epoch word in front of it, and the trace wrote a word in every cycle for 126 cycles. The host has the last turn at the memory port, after the trace and the threads; its read waited 110 cycles and was served in the first cycle the port was free.

That is how the port is meant to work, so the invariant was wrong and not the chip: it now counts only the cycles in which the port was free for the host. With that the same 20,000 cases pass at 12 threads, and 8,000 fresh ones at 16. But the test had found something worth knowing: a host that reads memory while the trace writes in every cycle is sent the previous word again, and the host port cannot tell it so. That is now in the limits of [TRACE.md](TRACE.md). A status bit would cure it; the RTL was frozen and it was left as a documented limit.

It has also raised one false alarm, found on 23 December with a seed no earlier run had used. When the trace ring shares the memory with thread data, a random program can point its memory pointer into the ring and read a record there. Which record it finds depends on the physical cycle the trace wrote it in, and the model has no physical cycles, so the two disagreed about a register. That is a limit of the design (docs/TRACE.md: thread data belongs below the ring), not a fault in the chip, but the comparison treated it as one. It now stops at the first instant a thread touches the ring. By a rough count this would have failed the CI job, which draws a new seed on every push, about one run in three.

### 28 December: the cure for that limit, and three more silences

The limit above had one cause: an SPI target cannot make its master wait, and the host port had no way to say that it had not kept up. Now it has. A memory word is taken whole in the cycle its first bit is sent; the next one is asked for when the second byte begins, which gives it three byte times to arrive instead of one; and a word that had not arrived raises `word not ready`, so a read is either right or flagged.

Looking for other places where the port could fall behind without saying so found three, all on the write side: a byte for a full FIFO was dropped, a thread start sent while an earlier one was still waiting for a free thread took its place, and a program or data word sent before the memory had taken the last one overwrote it. Each now raises `write lost` ([info.md](info.md) has the protocol). Killing all threads also drops a start that is still waiting; it used to start a thread right after the kill.

The first version of the new read logic asked for the next word a byte too early. The clock edge that ends every read then took a word nobody was reading, and `self_test_on_internal_wires` failed within minutes. That fault is now one of the planted ones (section 8). Two tests make the port fall behind on purpose: `host_read_while_the_trace_is_busy`, in which a pin that changes in every cycle keeps the memory port busy, so the read is flagged, done again and right; and `host_port_says_what_it_dropped`.

### What the random programs reach, counted

A random test is only as wide as its generator. `sh sim/coverage.sh` builds the lockstep simulation with Verilator's counters on and runs 3000 programs through it (CI does this on every push, with a fixed seed):

| | reached | not reached |
|---|---|---|
| Lines of the kernel, the trace memory and the memory wrapper | 126 of 130 | a function worked out when the design is built (2 lines), and what `kill` from the host does (2) |
| Branches | 181 of 188 | seven that only the host can take: clear the flags (2), stop every thread, a byte arriving for a thread that waits in `pop`, an edge record lost, the read pointer moved, a write to the word a thread has just fetched |
| Signal bits that went both ways | 4349 of 4664, 93.2 % | constants of the structure (a thread is not its own ancestor, the ids at the leaves of the choosing tree, bits of a shift that are always zero), the host's inputs, and the upper 22 bits of the epoch, which a short run does not reach |

Each line and branch not reached is listed in `tools/coverage.py` with its reason and with the test or proof that covers it instead; the run fails if one appears that is not on the list. The byte arriving for a waiting `pop` is there on principle: when it arrives is real time, which the model does not have, so lockstep fills the FIFOs before a run and leaves that wake to the proofs of the waits and to every protocol test that sends.

The first count, on 30 December, was 91.7 % of bits, and what was missing showed two holes in the generator. Every random program lay in the first 64 words of the memory, so the upper three bits of most threads' program counters never moved; and inputs 12 to 15 were never driven. Half the programs are now placed elsewhere, some across a carry of the counter and some up against the end of the memory, and all sixteen inputs move. Lockstep passed 20,000 programs after the change (1.7 million instructions, 15 million cycles): nothing was wrong in those places, but until then nothing had looked.

## 2. Does lockstep notice bugs? Plant some

`tools/mutate.py` changes one operator in the kernel or the trace memory (`&` to `|`, `==` to `!=`, an off-by-one), rebuilds, and runs lockstep. A planted bug that survives is a gap in the tests.

The first run of this on the present design caught 24 of 40. Most of what it missed was not bad luck but blind spots, and each one became a check: results were only visible if a program happened to export them (now every instruction is compared, with a state hash); a thread that hung looked like a thread that was late (now a retry may not go on without end, and nothing may run ahead of its time); the trace's bookkeeping was only checked loosely (now the epoch records, the freeze count and the flags are checked exactly); a missing late flag went unnoticed (now it is owed).

The latest run, `python3 tools/mutate.py 20 31 1200` and `20 32 1200` on 27 December, on the present RTL and the test as rebuilt since, caught **33 of 40**. (The same command on 22 December, on the RTL and test of that day, caught 28 of 40; the forty are drawn afresh from the source, so they are not the same forty.) The 7 that survived:

| Survivors | Kind |
|---|---|
| 4 | cannot change behaviour: two in branch prediction (a wrong guess is repaired a cycle later), one that makes "catch up without a new pick" apply less often, one that rewrites a register with its own value |
| 1 | the `edge lost` status flag for drive records, which lockstep does not compare and no pin test reads |
| 1 | differs only for a `pop` that has to wait for a host byte and joins in the same instruction. The generator can write one, but in 1,200 programs none made the difference show |
| 1 | a real gap: a pending thread-start record is not dropped while the trace is frozen, so a stale one can appear when it is armed again. The generator freezes and arms traces, but the comparison of the ring is loose across a freeze |

So of the planted bugs that can change behaviour, lockstep caught 33 of 36. The gaps are listed in [PLAN.md](../PLAN.md).

**28 December, the second version of the RTL** (`python3 tools/mutate.py 40 1 1500`; 685 places to choose from now): lockstep caught **26 of 40**. The 14 that survived:

| Survivors | Kind |
|---|---|
| 8 | cannot change what a program does: five in the guess at a thread's next word (a wrong guess is repaired a cycle later), one that makes a thread go back to the pick where it could have run on, one that decides a tie between two equal orders for a pin, one reset value that every start overwrites |
| 1 | makes the host's read cache forget more often than it need: slower, not different |
| 2 | reset values of status and pending flags in the trace memory, which lockstep does not read straight after reset |
| 1 | the host's read pointer into the trace, which lockstep does not go through; the trace tests on the whole chip do |
| 1 | a kill from the host that leaves a word in the pipeline valid. Lockstep never kills in mid-run. The proof `pipe` rests on "whoever is in the pipeline is alive" and rejects it; it is now one of the faults planted there |
| 1 | **real, and missed by every test**: a thread that finds its event in the newest sample ran on without going back to the pick. Its new time is then the present cycle, and a thread with a lower number that falls due in the same cycle should go first. 1,500 random programs did not make that show. It is now a statement of the proof `order` (a thread runs on only to a time strictly before the present, and only while nobody is ready), which the unchanged RTL satisfies and this mutant does not |

Counted plainly: of the 40, lockstep caught 26 and the proofs two more; nine cannot change what a program does; three (two reset values and the read pointer) are outside both. The aimed bugs of `tools/planted.py` (above) are the complement: 18 of 18, in the logic where the real bug was.

## 3. Protocols at the pins, against independent models

`test/test.py` drives the whole chip through its pins, host port included, in cocotb. The far end of each link is a Python model written from the protocol's rules, not from the firmware: a UART, an SPI device for all four modes, an I2C master and an I2C device that stretches the clock and hangs, a Manchester line with an FCS from `zlib`, a USB bit stream with stuffing and a CRC16 written from the USB 2.0 text, a quad SPI flash, a CAN sender and bus monitor (its CRC-15 checked against a published worked frame), an SWD debug port, a 1-Wire device. The last three are in `tools/devices.py`. In the CAN test two transmitters and a receiver on the chip are three nodes on one bus with the model as the fourth: a frame alone; two frames started in the same instant, where the lower identifier goes on and the other is sent again afterwards; frames that are stuffed in every field; a frame from outside with a wrong CRC, which the receiver does not acknowledge; and a frame with no receiver.

| Test | What it shows |
|---|---|
| `uart_full_duplex`, `spi_all_modes`, `spi_target`, `i2c_target`, `i2c_controller` | the three required protocols, both roles, with aborts, repeated START, NACK, a stretched and a stuck clock |
| `ethernet_10base_t` | preamble, SFD and FCS made and checked on chip; a 1518-byte frame received into data memory |
| `usb_low_speed` | NRZI, bit stuffing, CRC16 both ways; clock recovery with the far end 1.5 % off |
| `autobaud_by_race` | four receivers race; the one with the right baud rate kills the rest |
| `three_at_once` | UART, SPI and I2C at the same time on one issue slot, no late flag |
| `self_test_on_internal_wires` | the unmodified I2C controller talks to the unmodified I2C target inside the chip |
| `eeprom_emulator` | an I2C EEPROM backed by data memory, with the host reading and writing beside it |
| `spi_flash_emulator` | a 25-series SPI flash memory backed by data memory, at 4 MHz: identification, status, reads from even and odd addresses, a read cut off by CS, the host changing bytes beside it |
| `uart_fast` | the UART at 6 and 8.57 Mbaud with both directions back to back, and at 12 Mbaud one way at a time; the sender's clock up to 1.6 % off and at every phase against the chip's |
| `spi_at_10_mhz` | an SPI controller at six cycles to the bit that reads each answer two bits late; with the host's bytes at hand and with the host behind |
| `quad_spi_flash` | four-bit-wide I/O at 10 MHz: 200 bytes in one read, and every clock of it six cycles long |
| `jtag_controller` | reads the IDCODE of an IEEE 1149.1 TAP model, then BYPASS |
| `ps2_host` | bytes from a device model, a parity error, and a host-to-device byte that cuts off the receiver |
| `trace_with_a_program_as_trigger` | the ring wraps, a sniffer thread freezes it on an I2C NACK, the time stamps are exact |
| `record_on_chip_replay_in_model` | see below |

Every test ends by checking that no late flag was raised.

## 4. Record on the chip, replay in the model

Lockstep shows that the model predicts the chip for random programs. `tools/replay.py` turns that around and uses it on real firmware: it takes a trace recorded by the chip (pins, thread starts, what threads found in the FIFOs), runs the model from it, and requires the model to write the same records at the same times and to drive the pins in the same cycles. The test does this for a UART session and an EEPROM session.

This is a check, and it is also a debugger: after a replay the model holds every instruction and every register of a run that happened on the chip.

## 5. The same tests on gates

The protocol tests run unchanged on the netlist of the layout itself, with its buffers, clock tree and hold cells, IHP's cell models and IHP's SRAM model (`make GATES=yes` in `test/`). CI does this after every layout (the `gl_test` job of the `gds` workflow), and `main` moves only when it has passed: on 29 December all 33 tests passed on the netlist of the layout on `main`, the full-speed USB device and the keyboard among them. The delays are zero: this checks that the netlist is the design, not that it is fast enough, which is the timing analysis's business (docs/LAYOUT.md). The two subsections below go further: a proof that the netlist is the RTL, and the same tests with the layout's delays. (History: on 26 December 17 tests passed on a netlist from `syn/synth.sh` at 16 and at 12 threads, before CI ran them.)

### The netlist proved to be the RTL

Tests on the netlist show that it does what the RTL does on the runs that were tried. `formal/lec.py` asks the other question, the one `formal/same.sh` asks of two versions of the kernel: is the layout's netlist the same machine as the RTL, for every input and for ever? It takes the netlist the layout flow wrote (38,574 cells with logic once 66,986 of fill, decoupling and antenna diodes are left out; 4,125 of them flip-flops) and the PDK's liberty file, from which Yosys learns what each cell does, so the cells' simulation models are not part of it.

- **Side by side.** The RTL as it stands in `src/` and the netlist get the same inputs in every cycle, reset among them, and one output is added: "some output of the two differs". The outputs are the chip's 24 and the 330 pins of the two memories. Both start with every flip-flop at 0. As a circuit that is 192,838 AND gates and 8,254 flip-flops.
- **That output never rises.** ABC's signal correspondence looks for nets of the two machines that are equal, opposite or constant in every state the pair can reach, and proves all of them together by induction: if they hold in one cycle they hold in the next, for every input. Nobody tells it which flip-flop of the netlist is which register of the RTL. It has to find for itself that 277 of the RTL's 4,402 register bits have no flip-flop in the netlist, because synthesis found them constant, or copies of others, or read by nobody; that four registers which reset to 1 were built as flip-flops that hold the opposite; and that a thread number is never 14 or 15, where the RTL reads the fifteenth of fourteen threads and the netlist is free to do anything. After 210 rounds, 4.5 million proofs by SAT and 14,872 candidates refuted, nothing is left of the double machine, and its output is the constant 0. That took 39 minutes on one processor.
- **Reset leads to that start.** A chip does not power up with every flip-flop at 0. For each machine alone Yosys proves that one clock with reset low leaves all its flip-flops in a state that does not depend on the state before (two copies, any two states, same inputs: after that clock they agree in every flip-flop). So the state after a reset is the one the proof's start reaches by one clock under reset, and the proof covers everything after it. The same question without the reset must fail, and does.

Together: from the first clock with reset low, at every clock and for every input, the netlist puts on the chip's outputs and on the memories' pins what the RTL puts there.

What it leans on: the memories are a box in both machines, with a free output that is the same for both, so that the same macro with the same pins gives the same data is taken for granted; an x in the RTL is read as 0, and the proof passing says the netlist agrees with that reading wherever the chip can get to; and the proof knows one clock and no clock tree, so each flip-flop's clock pin is followed back through the netlist: all 4,125 arrive at `clk` through buffers only, 667 cells of clock tree.

**Would it notice?** 24 cells of the netlist, taken at random, each get an inverter on their output in turn: the proof failed for all 24, after 1 to 23 rounds. A cell of the clock tree inverted is found by the clock check, for all 4,125 flip-flops. And the proof itself failed once, usefully: ABC gives a candidate up when the SAT solver has spent 1,000 conflicts on it, and on the layout's netlist, which timing repair has reshaped far more than plain synthesis does, 74 were given up and the proof stopped short. The script now starts the same proof with three limits side by side and takes the first that succeeds; with 30,000 conflicts nothing is given up. A first version of the reset proof compared nothing, because the flip-flops' nets had no names it could select; it passed, and it went on passing without the reset, which is how it was caught.

**Proved a second way.** The first version of the script went about it differently, and its one run on the layout's netlist finished while the present version was being written. It paired the nets of the two designs by name, as `same.sh` does: 4,997 pairs, all 4,125 flip-flops, the 24 outputs and the 330 memory pins among them. It asked Yosys' optimiser which registers of the RTL synthesis would have removed (106 constants, 103 copies of another) and had Yosys prove those 209 statements and the one about thread numbers by induction from reset; it found the four flip-flops that hold the opposite of their register by proof; and then Yosys proved each pair by SAT: if all pairs agree in one cycle, this pair agrees in the next. 4,467 pairs proved, none left (the other 530 are one net in both), 24 planted faults of 24 found. It took 5 hours 7 minutes on four processors, of the six a job may take, because a register bit of the kernel's execute stage costs the SAT solver 25 to 50 seconds when it is handed two unlike circuits and no inner points where they agree. Finding such points is what signal correspondence is for, and why the version in the repository uses it. The two share Yosys' reading of the RTL and of the cells and nothing else: one is told the correspondence and proves it pair by pair, the other has to find it.

CI runs this after every layout, on the netlist of that very run (job `lec` of the `gds` workflow), and `main` moves only when it has passed. Its result is a line in the job's log:

    LEC: the netlist is proved to be the RTL, at the chip's 24 outputs and the 330 pins of the two memories, from reset on and for every input; 51 minutes

Not covered: time (the timing analysis, and the run below), the inside of the memory macro, and whether the layout's polygons are this netlist (the flow's LVS).

### The same tests with the layout's delays

At zero delay the netlist is a copy of the RTL that happens to be made of gates: a path that is too slow, a wrong timing constraint, or a clock that arrives late at one flip-flop cannot show. So the tests run a third time, on the same netlist with the delays the layout flow extracted. Its timing analysis writes a file for each corner with the delay of every cell and of every branch of every wire (38,380 cells, 143,809 paths through them, 92,468 wire branches), and the simulation takes its delays from that file (`make GATES=yes SDF=...` in `test/`; job `gl_sdf` of the `gds` workflow, in five parts for each corner). Two corners: the slow one (1.08 V, 125 C), where a signal that arrives too late is the danger, and the fast one (1.32 V, -40 C), where one that arrives too early is.

What it took, all of it in `test/`:

- **The wires' delays are moved into the cells** (`sdf_fold.py`). Icarus Verilog can read a delay for every branch of every wire, and with 92,468 of them it did not get through the first clock cycles in half an hour. So each wire's delay is added to the cell that drives it: the longest branch for the slow corner, the shortest for the fast one, which is the worse figure for the question each corner is there to ask. What is lost is the difference between the branches of one wire; on a clock net the largest is 0.03 ns.
- **The memory macro**'s model has its timing in a form the simulator cannot read. Its clock-to-output delay is taken from the same file (7.0 ns at the slow corner, the longest of the 64 output bits with their wires; 2.3 ns at the fast one, the shortest) and applied by a wrapper around IHP's behavioural core (`sram_sdf.v`).
- **The tests drive and read the pins on the clock's falling edge.** At zero delay it does not matter where in the cycle that is. Here it is put 13.4 ns after the rising edge: the timing analysis requires every output to be settled 13.3 ns after it, and an input then has the rest of the cycle. The testbench prints how late an output really moved: 2.67 ns at the slow corner and 1.13 ns at the fast one, the same in every test, since every output leaves from a flip-flop.
- The cells' own setup and hold checks do not run (the simulator has none). What this shows is whether the chip, with every delay in place, still passes its tests, not by what margin; the margins are the timing analysis's ([LAYOUT.md](LAYOUT.md)).

Result (31 December, on the layout that is on `main`): **at each of the two corners all 35 tests pass**, 5.6 million clock cycles of the chip at 60 MHz, and sigrok's decoders agree on all 36 of their programs. The delay file leaves the simulator nothing to complain of, and a run takes about twice as long as at zero delay. CI does this after every layout on the branches a submission is built from, and `main` moves only when it has passed.

## 6. Static checks

- Verilator `-Wall` is clean on the whole design.
- Yosys `check` after `proc` reports no problems. (An earlier version shared loop variables between a clocked and a combinational block; the layout flow rejects that, rightly.)
- `syn/synth.sh` maps to the IHP cells and runs OpenSTA at the slow corner. This is before layout, so without wire delay.
- `tools/moasm.py -l` gives, for each program, the smallest latency at which it cannot be late when running alone. It also refuses a loop that never lets time pass.

## 7. The compiler: simulator, model and RTL

`tools/mosv.py` turns SystemVerilog into Moirai programs ([COMPILER.md](COMPILER.md)). Its check has the same shape as lockstep, with three executions instead of two. `tools/svcheck.py` runs the source in Icarus Verilog and the compiled code in the reference model, on the same input waveforms and host bytes, and compares every output pin in every clock cycle and every host record with its time stamp. Then the compiled code runs on the RTL (the Verilator build of section 1) with the pins the model saw, and the RTL is held against the model as in lockstep: every instruction, every pin in every cycle, every record.

- `tools/svtest.py`: 28 of the 29 programs in `sv/` on 34 stimuli (TDM audio, RC-6, DSI and the PT2262 code joined with the second batch of sigrok tests; thirteen more joined on 28 December with their sigrok tests; DShot, DMX512, LIN and I2S joined on 28 December; the autobaud race at four line speeds; the I2C controller writing, reading, refused, and timing out against a target that holds the clock; the 1-Wire controller reading a device's ROM, and with nobody on the wire). All the same in all three over the whole run; 2.4 million cycles.
- `tools/svfuzz.py`: 2,000 random programs in the last run (28 December, on the RTL as it stands): **1,138 the same in all three in every cycle, 0 mismatches.** 234 agreed with the simulator but overran the chip's time budget on the RTL, and were reported as that (see below). 77 were set aside as ambiguous: they differed, and in each a thread had read a pin in the very cycle it changed, which Verilog leaves open. 551 were refused by the compiler: 447 for needing more than eight registers, 84 for giving a pin two levels in one instant, 20 for arithmetic where 32 bits and 16 differ. Compared: 15.0 million cycles, 102,364 output changes, 62,364 host records, 116,367 words of compiled program. 574 of the 1,138 had a pin they both drive and read. The lag the checker estimates without the RTL was within two cycles of the RTL's own in 1,282 of 1,338 runs
- A pin the program both drives and reads is a wired-AND bus in all three: the program's own drive comes back `LAT + 4` cycles after it was written, as the test `loop_delay` measures on the chip (until 28 December all three used `LAT + 2`, two cycles short of the chip: the two flip-flops every input passes had been counted as the whole way back). A device on the bus is a Python model that answers the chip model cycle by cycle; what it did is replayed to the simulator.
- The random programs and the examples found these on the way, all in COMPILER.md: the chip keeps the lower of two levels written to a pin in one instant where Verilog keeps the last; a register delay is read before the instruction it rides on takes effect; an expression that overwrote a variable before reading it; the winner of a `join_any` carrying on in the wrong frame; host channels inside a task branch; the chip's `join` waiting for a `join_none` branch as well; Verilog's 32-bit arithmetic letting a carry back in through a right shift or a comparison where the chip has 16 bits (now refused, with the way to write it); a record written before the log was open, and inputs that did not all change at the same moment (both the test bench's own races); a slip in the compiler's pin check itself, and a second one that CI's fresh seed found on 28 December (a branch started by an instruction that also lets time pass for its parent was taken to start after that time, so a pin the parent had just written and the branch wrote again in the same instant went unnoticed); and a background branch stopped in the very cycle it acts, which is a race in Verilog and was a fault of the generator.
- **The time budget.** The reference model has no clock for the work itself, so a program can agree with the simulator and still ask more of the chip in one instant than it has time for. The first run on the RTL showed it at once: the autobaud race started four threads in one instant, and the I2C controller did a transfer's bookkeeping in another. Both were inside what the simulator comparison called "the same". The hand-written autobaud program turned out to do the same thing at its start; none of its tests looked at the late flag, and now they do. The checker now takes the lag from the RTL (or estimates it without one) and reports such a program with the time and the word; the two examples were given a few cycles of air, and a fork whose branches begin with delays now starts them one after another. A quarter of the random programs are written to overrun, to see that they are reported.
- Four deliberately wrong compilations of the UART are each caught.
- Four tests in `test/test.py` run all seven compiled programs on the RTL through the chip's own host port, with the late flag checked: `onewire_from_systemverilog` (against the device model the checker uses), `uart_from_systemverilog`, `systemverilog_programs` (the SPI controller against a responding target, the LED string driver, the pulse-width meter, the baud-rate race at two speeds) and `i2c_from_systemverilog` (the hand-written controller's test with the compiled one in its place). The SPI one found that a controller which samples on the edge it has just written reads the previous bit, because outputs appear up to 16 cycles after the program's time; the example samples half a period later.

Weak points: a quarter of the random programs are refused (they are written without regard for the eight registers), the comparison is against one simulator, and only the I2C and 1-Wire examples have a device that answers. CI runs `svtest` and 600 random programs, three ways, on every push (`.github/workflows/sv.yaml`).

## 8. Proofs, and how the proofs were tested

[formal/README.md](../formal/README.md) lists what is proved for every program and every input: the kernel's three rules and its late flag, every instruction against a second writing of the instruction set, the pipeline, the waits, the families and what each family instruction does, the trace and data memory, the host port and the FIFOs. The blocks are proved separately, each with everything around it left free, and what one assumes of another (a record is offered only when there is room, an acknowledge answers a request) is asserted in the other's proof.

Every proof is run against planted faults, 138 of them, and a proof that still passes with its fault in place counts as a broken proof. That has caught proofs twice.

- The five statements about the ancestry of threads are too much for the solver at once beyond six threads. For 14 and 16 threads they are proved a thread at a time, each task taking all the statements as given for the cycle before. The first version of those tasks passed for every thread, and went on passing with three of the four planted family faults in place. A property written inside a clocked block is looked at one step late, and that was the very state the assumption covered: each task assumed what it was there to prove.
- The proof of what `usurp` does took the ancestry to be in order after the instruction as well as before it, and so could not see a `usurp` that left it out of order. Two planted faults passed.

Both were mended the day they were written, and every planted fault is caught. The lesson is the one the lockstep test taught on 25 December: a check has to be seen to fail.

### A change made for timing, proved to change nothing

On 28 December the kernel's write-back was rebuilt for speed ([LAYOUT.md](LAYOUT.md)): which flip-flops take a result is now decided by registers, and the two decisions that are known late in the cycle (does the instruction take effect, is its thread put away) only choose between the new value and the old one. Nothing a program can see was meant to change, and that is a statement about two circuits, not about programs, so it was not left to tests.

`sh formal/same.sh <commit>` takes the kernel as it was in that commit and as it is now, pairs every register and every output by name, and has Yosys prove that from equal states and equal inputs every pair is equal one clock later. Both start from the same reset values, so they are equal for ever: 4,413 bits at 14 threads and 4,631 at 16, none left over. The proof needs one fact about the states the kernel can reach, that the thread in stage X is ready and neither free nor waiting; `kin14` and `kin16` prove it. Without it 504 bits are left unproved, the saved state of a thread, and they should be: the old kernel wrote that state only when it put a thread away, the new one writes it back in every cycle the stage is valid, and the two differ exactly where a thread in X could at the same moment be started or woken by somebody else.

The check was tried on five wrong kernels first. Four were reported, in the registers the change touched; the fifth differed from the right one only in a term that is always false, and passed, as it should.

## 9. Can a program be late? Every input, not the ones a test tried

Everything above leaves one question to the tests: does a given program keep the late flag down? The kernel's
proofs say the flag is honest, lockstep says the chip is the model while it is down, and a protocol test says it
stayed down for the bytes that test sent. `formal/late/` answers the question for every input, for three
programs so far ([formal/README.md](../formal/README.md), "Can a program be late", has the method and what it
assumes):

- **The kernel's own RTL is searched.** Yosys makes `src/moirai_core.v` a graph of 63,000 gates; it is simulated
  in three values, with everything that decides timing known and all data unknown, from reset through every
  state the machine can reach. In each of them the late flag must be known to be down. Whatever comes out
  unknown and decides timing (a branch on data, a host byte that is there or not, an edge on a pin with no rule)
  is decided both ways.
- **Why it ends.** Three facts about one step of the kernel, each proved by ABC as an equivalence of two copies
  of the circuit: the kernel uses only differences of times, so every state is shifted back to time zero; what
  the search forgets cannot matter; a sleeping thread's time matters only in the cycle it arrives, so a long
  delay stands for every longer one. Each proof is repeated without its condition and must fail.
- **What it found.**

  | Program | Outside | Never late at latency | Latest pin write | States, time |
  |---|---|---|---|---|
  | `fw/spi_target.s` | any SCK of 4 cycles or more to the bit (15 MHz), any duty cycle; chip select 12 cycles before, after and wide; MOSI free | 6 | lag 5 | 130,857, 39 s |
  | `fw/uart.s`, both directions | at 52 cycles to the bit; RX free; host free | 15 | lag 14 | 592,867, 144 s |
  | the same | **every bit time of 18 cycles or more** (3.3 Mbaud); RX free; host free | 15 | lag 14 | 64,940, 40 s |
  | `fw/spi.s`, the controller | **every half bit of 12 cycles or more**; MISO free; host free | 11 | lag 10 | 1,451, 1 s |

  One step past each of those the search has to find lateness, and does: the SPI target at 3 cycles to the bit
  (56 cycles from reset), with chip select timing of 6 (20), at latency 5 (64); the UART at latency 14 (36); the
  SPI controller at latency 10 (134).
- **A bit time is not a number here.** The register that holds it is unknown to the search; what is assumed is
  that each delay taken from it is longer than the lag of the instruction that takes it by two cycles or more,
  and the search reports the least delay for which that holds. So the UART's row is every baud rate up to 3.3 Mbaud
  at once.
- **The UART at 15 was news.** Two of its tests run it at latency 10. The case that needs 15 is a stop bit read
  low while a start bit of the transmitter is due: the receiver's error path, then two waits that are already
  satisfied, each costing a new pick that the receiver wins. The transmitter's start bit is issued 14 cycles
  after its time. The tests never had that coincidence; the search has every coincidence.
- **Two together are late.** The UART and the SPI controller, the second started at any moment 24 cycles or
  more after the first, at latency 16: 42 cycles from reset the search has the SPI program's first instant,
  five instructions, arrive behind the end of a received byte, and its fifth instruction, which lowers chip
  select, runs 16 cycles after its time. The test that runs three programs at once starts them once, and never
  met it. For these two there is no latency at which the flag is certain to stay down.
- **Held against Icarus Verilog.** For every proved case, 60,000 cycles of random runs: the graph's state is the
  RTL's in every bit of every register in every cycle, and every state of the RTL lies inside one the search
  visited. An environment proves nothing if it is stricter than it reads (one was), so each has outputs for the
  tightest things it claims to allow, and the search must have seen them all.

Times are on two cores; CI runs the lemmas and the cases on every push (workflow `late`).

## Decoders written by others

Every model the tests compare the chip with was written here, from the same reading of a protocol's rules as the program under test. A misreading would sit in both. sigrok's protocol decoders (libsigrokdecode, made for logic analysers) are independent of all of it. `tools/sigrok.py` hands them the levels of the pins, one sample per clock cycle, and the test compares what they report with what was sent. On 28 December this was done for the full-speed USB device (sigrok's `usb_signalling`, `usb_packet` and `usb_request` report the nine control transfers of an enumeration with every descriptor byte) and for thirty-six more entries in `decoded_by_sigrok` ([PROTOCOLS.md](PROTOCOLS.md)): 44 of the 47 protocols in all. Where a protocol carries a CRC, a parity or a checksum, the decoder works it out for itself: the CRC-32 of USB Power Delivery, FlexRay's header and frame CRCs, Modbus's CRC-16, the checksums of Qi, Maple, LIN and the DHT22. It paid at once: the LIN program and the LIN decoder written here shared a wrong rule for the checksum of diagnostic frames, and sigrok's decoder did not; and the Qi program left its last bit unfinished, which only a receiver could notice. Eight older tests (SPI, I2C, the EEPROM emulator, 1-Wire, CAN, SWD, JTAG, low-speed USB) record their pins and show them to sigrok too. Three protocols have only the models written here: 10BASE-T and DShot, for which sigrok has no decoder, and PS/2, whose decoder counts the host holding the clock low as a bit. In CI the `test` workflow installs sigrok-cli and requires it; elsewhere a test says that it is missing and goes on.

## The files for the board, before there is a board

[board/](../board/README.md) holds what the demo board's computer needs: a driver for the host port, the glue to the board, and eight steps for a first power-on. They are written for MicroPython and cannot be tried where they belong until a chip exists, so they are tried everywhere else.

- **Against the chip.** The test `bring_up` runs the driver and the script as they are, in a thread beside the simulation: each of their SPI transfers is played on the host port's pins, and where the script asks the board something (what do the outputs show, drive the pads, time this pulse, be the SPI controller that reads the emulated flash, be the I2C controller that finds the emulated EEPROM) the testbench answers. Eight steps, all passing, on the RTL and on the netlist of the layout.
- **A script that cannot fail proves nothing.** So the board is broken: each of the 8 pads, 6 outputs and 5 inputs is held low, then high, one at a time. On all 38 the step before the pins still passes, the pins step fails, and its message names the right group of pins.
- **Under the board's interpreter.** The run leaves a record of the 190 calls the script made and what each returned. `test/replay_bringup.py` runs the same two files under MicroPython (1.26 in CI) and answers from the record: they must make the same calls in the same order and come to the same eight results, and they do. This checks the language, not the chip.
- **The glue, on stand-ins.** `board.py` talks to the `machine` module and the board's SDK. With `--board` the replay puts stand-ins for both underneath it (`test/fake_board/`) that check which pins it took for the host port, that each chip select is low exactly when a transfer runs, and that inputs and pads are as the script asked at every step. The first run found a real mistake: an attribute with the name of a method. The stand-ins are written from the SDK's source; they would not find a misreading of it.

## What is not verified

- The files for the board have not run on a board. The SDK calls and the behaviour of the RP2's pins are taken from source and documentation.
- The voltage drop is computed for the average current only (the flow's estimate of the power, 21 mW at 60 MHz at the typical corner), from the Metal4 stripes down, and with the two memories taken out of the picture so that OpenROAD will analyse the supply at all: at most 2.7 mV even if the current had to travel the stripes from their ends (docs/LAYOUT.md). No peak current, nothing above the stripes, nothing inside the memories.

- The gate-level run with delays (section 5) has no setup and hold checks inside the cells, takes the memory's timing as one clock-to-output delay, and gives every branch of a wire the delay of its worst branch. It shows that the laid-out chip passes its tests at 60 MHz at the slow and at the fast corner; by how much is the static analysis's to say: at the slow corner by 2.2 ns (docs/LAYOUT.md).
- The proof that the netlist is the RTL (section 5) stops at the memory macro's pins and at the netlist: that the macro does what its model does, and that the layout's polygons are the netlist, are IHP's and the flow's LVS's business.
- Nothing has run on an FPGA or against real parts.
- The proofs in [formal/](../formal/README.md) do not cover: that picks and pipeline together give the model's schedule from end to end, which is the lockstep test's job; the two synchronising flip-flops on every input and the wiring between the proved blocks; the SRAM macro itself.
- Several threads busy at the same instant can exceed the latency. The chip reports it (late flag, largest-lag register), and the compiler's checker measures it for a given run (section 7). Three hand-written programs are proved free of it for every input, each alone (section 9): the SPI target, the UART and the SPI controller. The same search finds the UART and the SPI controller late together, at any latency, when the second is started at the wrong moment. For the other programs, and for other programs together, there is only the late flag in their tests. The proofs of section 9 take the trace memory as a port that accepts a thread's record within eight cycles, which is seven other records in front of it; they start from reset; and they are a search over 128-bit hashes of states.
- The host port is tested at one SCK rate and phase. Its proof lets chip select, clock and data do anything in any cycle, but takes them as the two synchronising flip-flops hand them on: it says nothing about a clock too fast for those to follow (SCK above an eighth of the chip's clock).
