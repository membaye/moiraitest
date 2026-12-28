# Moirai

**A discrete-event kernel in silicon.** An entry for the Jane Street protocol emulator ASIC competition (Tiny Tapeout, IHP CMOS5L, 8x4 tiles).

Hardware folks emulate protocols every day, in testbenches. They fork a thread, wait for an edge, wait some time, race a timeout against a response, and kill the loser. Moirai is a chip whose instruction set is exactly that. It is named after the three Fates, who by myth spin, measure, and cut the threads of life.

```
idle:   nop              @neg CS      // SPI target, mode 0: the whole program
        spin shift                    // start shifting beside me
        nop              @pos CS
        cut                           // CS rose: whatever the shifter was doing, it is over
        pin  MISO=z
        jmp  idle
shift:  pop  r0, 0, try
        setn 8
        out  MISO, r0, msb   @pos SCK
        in   MOSI, r1, msb   @neg SCK   loop1
        push r1, 0
        jmp  shift
```

## Try it in a browser

[`docs/playground/index.html`](docs/playground/index.html) is one page with the chip's RTL in it, compiled to WebAssembly (Verilator, then Emscripten), and the project's assembler, compiler and reference model. Write a program, say what is wired to the pins, press Run: it draws every pin in every cycle, the threads that ran and how many cycles late the single processor served each, and it runs the reference model on what the RTL saw and says whether the two agree. Eight examples are loaded: the UART, an LED string written in SystemVerilog, four threads racing to find a baud rate, two CAN nodes on one chip that start a frame in the same cycle, USB Power Delivery made by two threads that never speak to each other, a FlexRay frame at 10 Mbit/s, an emulated humidity sensor answering its reader, and an SD card with its host, both on the chip.

GitHub shows an HTML file as text. To use the page, download it and open it, or view it through [htmlpreview](https://htmlpreview.github.io/?https://github.com/membaye/moiraitest/blob/main/docs/playground/index.html). `python3 tools/playground/build.py` builds it again from the sources.

## The idea

Most programmable I/O engines get exact timing by giving every thread its own hardware or its own fixed slot. Moirai's 14 threads share one issue slot and still have exact timing, because time is part of the program, not a side effect of running it.

- Each thread has its own logical time; `@neg p` sets it to the moment of the edge. `#n` adds to it. Nothing else changes it.
- The past is addressable: inputs go into a 16-cycle history. A thread that runs a little late still reads each pin as it was at its logical time, and still finds an edge that has already gone by.
- The future is writable: outputs go into a 16-slot schedule and appear a fixed latency after their logical time.

So while a thread stays within the latency, when it was issued cannot be seen at the pins. If it ever falls behind (a pin write later than the latency, a read older than the history, or anything at all 31 cycles late), a flag says so, and the tests compare the chip with the ideal machine right up to that point.

![Block diagram: host port, program memory and FIFOs; fourteen threads, a three-stage processor and four frames; the pin history, the output schedule and the pins; the trace and data memory](docs/img/architecture.svg)

## Verilog in, protocol out

Since the instruction set is a testbench's, a testbench can be the program. `tools/mosv.py` compiles a subset of procedural SystemVerilog to Moirai, and the source stays an ordinary file a simulator runs:

```systemverilog
initial forever begin                              // UART receiver
  wait (rx);
  @(negedge rx);
  #(BIT + BIT/2);
  repeat (8) begin d = {rx, d[15:1]}; #BIT; end
  if (rx) host_put(0, d >> 8);
end
```

`fork ... join_any` followed by `disable fork` becomes `spin` and `usurp`; a task called in several branches runs in a frame per branch; a pin that is driven and read is two ports with one number. The whole UART in `sv/uart.sv` compiles to 23 words, against 19 written by hand, with the same single-instruction bit loops, and passes the same test on the RTL. `sv/i2c.sv` is an I2C controller with clock stretching and a time limit, the limit written as a `fork ... join_any` between the transfer and a delay; `sv/onewire.sv` and `sv/ws2812.sv` are a 1-Wire controller and an LED string driver.

The compiler is checked the way the chip is: against something independent. The source runs in Icarus Verilog, the compiled program in the chip's reference model and on the RTL, and all three have to agree on every output pin in every cycle, for the programs in `sv/` and for random programs. The RTL run also says whether the chip has time for the program: a simulator does any amount of work in an instant, the chip about a dozen instructions. [docs/COMPILER.md](docs/COMPILER.md) has the subset and the places where the chip and Verilog differ.

## What "races" do for the system

| Problem | Usual answer | Here |
|---|---|---|
| I2C START and STOP in mid-byte | checks inside the bit loop | a watcher thread kills the byte thread |
| Timeout on a stretched clock | a counter in every wait | a parent that waits, and a child that `usurp`s it on success |
| USB clock recovery | a digital PLL | every edge kills the sampler and starts a new one |
| Unknown baud rate | measure, divide | four receivers with four beliefs; framing errors kill the wrong ones |
| Is the CAN bus free? | a counter that every dominant bit resets | a thread that waits eleven bits, and a watcher that takes its place at the first dominant bit |
| Several CAN nodes | several controllers | the same program in several frames, each with its own pin: they arbitrate against each other |

![Two transmitters on one chip start a CAN frame in the same clock cycle; the one with the higher identifier stops at the first bit that differs and sends again later](docs/img/can_arbitration.svg)

## It remembers

A second memory writes down what happens: pin edges, what the chip drove, and what the threads made of it, all on one clock. A record that a thread writes carries the thread's logical time, so a decoded byte is stamped with the edge it came from, not with the moment the program got round to reporting it.

```
53585  pins   uio=11111110 ui=10011111
53616  pins   uio=11111111 ui=10011111      <- ninth clock, SDA high: nobody answered
53616  ch1     0084                         <- the sniffer thread's reading of the address
53616  freeze by thread 1 at pc 0x06a       <- and its decision to stop the trace
```

- **A trigger is a program.** The trace runs as a ring until a thread says `freeze`. The twelve-instruction sniffer in `fw/trig_nack.s` follows an I2C bus and stops the trace when an address goes unanswered. What led up to it is still there.
- **A run on the chip can be replayed in the model.** Scheduling cannot be seen, so the program, the pins, the thread starts and the FIFO contents fix everything. The trace records those, and `tools/replay.py` reruns the session off line, checks that the model does exactly what the chip did, and then shows every instruction and register of it.
- **Threads have memory.** The same SRAM is 2 KB of data for threads, which the host can read and write too. That is what turns an I2C target into an I2C EEPROM (`fw/eeprom.s`) and lets Ethernet take a full-size frame.

More in [docs/TRACE.md](docs/TRACE.md).

## One chip, these programs

The newest and fastest is a full-speed USB device, which with one more endpoint is a keyboard: [docs/USB.md](docs/USB.md). All forty-seven protocols, and the forty-four of them that are judged by decoders nobody here wrote: [docs/PROTOCOLS.md](docs/PROTOCOLS.md).

| Program | Words | |
|---|---|---|
| `uart.s` | 19 | full duplex |
| `spi.s`, `spi_target.s` | 16, 13 | all four modes; a target that CS can cut off at any bit |
| `i2c.s`, `i2c_target.s` | 67, 39 | clock stretching with a timeout; repeated START, abort in mid-byte |
| `eeprom.s` | 51 | a 24C02-style EEPROM, contents in data memory |
| `eth.s` | 88 | 10BASE-T: Manchester, preamble, FCS made and checked, 1518-byte frames |
| `usb_ls.s` | 94 | low-speed USB packets: NRZI, bit stuffing, CRC16, clock recovery |
| `usb_fs.s` | 264 | a full-speed USB device, 12 Mbit/s, five clock cycles to the bit: it is reset, enumerated, addressed and configured by a host (SETUP, IN, OUT, NAK, STALL, descriptors from data memory), answering 4.9 to 5.4 bit times after each packet; two instructions to the bit when receiving |
| `usb_kbd.s` | 318 | the same device with an interrupt endpoint: a USB keyboard. The board's computer hands it key reports; a host enumerates it, reads its HID report descriptor and types "Moirai" from what endpoint 1 answers |
| `usbpd.s` | 129 | USB Power Delivery on the CC wire: biphase-mark, 4b5b symbols, CRC-32; two threads, one pumping bits and one feeding it symbols from a table |
| `flexray.s` | 40 | FlexRay frames at 10 Mbit/s, six clock cycles to the bit, with the 24-bit frame CRC |
| `spdif.s` | 53 | S/PDIF stereo audio, biphase-mark at 6 Mbit/s of cells, preambles and parity |
| `maple.s`, `qi.s`, `pdi.s` | 46, 41, 22 | the Dreamcast's Maple bus (two lines that swap clock and data); Qi wireless-charging packets; the AVR XMEGA programming interface |
| `sdcard.s` | 130 | an SD card's command line, both ends: a host thread and a card thread in two frames, each with its own CRC-7 |
| `gpib.s`, `modbus.s`, `parallel.s` | 15, 28, 6 | IEEE-488 with its three-wire handshake; Modbus RTU with CRC-16; a parallel port with strobe |
| `can.s` | 159 | CAN 2.0A at 500 kbit/s: transmitter with arbitration and retry, receiver with CRC check and acknowledge; stuffing and CRC-15 by the chip's bit engine |
| `swd.s` | 111 | ARM Serial Wire Debug host: line reset, requests, ACK, turnarounds, parity |
| `qspi.s` | 32 | quad SPI flash read, four data lines |
| `jtag.s` | 14 | JTAG controller: any TMS/TDI sequence, TDO back |
| `ps2.s` | 41 | PS/2 host, both directions, parity checked |
| `autobaud.s` | 34 | finds the baud rate by racing four receivers |
| `trig_nack.s` | 12 | a trace trigger |
| `loop.s` | 11 | measures the way round a pin: a program sees its own write the latency plus four cycles later |
| `sv/*.sv` | 10 to 82 | compiled from SystemVerilog: UART, SPI, I2C, 1-Wire, WS2812 LED string, pulse-width meter, baud-rate race, and since 28 December DShot600 (27 words), DMX512 (17), a LIN master with parity and checksum (72), an I2S transmitter (48), and eighteen more that [docs/PROTOCOLS.md](docs/PROTOCOLS.md) lists, from infrared remote controls to an emulated DHT22 sensor |

The hand-written ones are more than 1,500 words together and the program memory holds 512, so the host loads the set it wants; a load is a few milliseconds over the host port.

## Status

Simulation, synthesis and layout. Nothing on silicon or an FPGA.

| Check | Result |
|---|---|
| Protocols at the chip's pins (`test/`) | 28 tests, all passing on the RTL; the 26 that existed when the second version of the RTL was laid out pass on that layout's netlist too, the full-speed USB device included (28 December). In `decoded_by_sigrok`, thirty-six entries are judged by sigrok's decoders, written by others for logic analysers: UART, MIDI, WS2812, DMX512, LIN, I2S, NEC, RC-5 and RC-6 infrared, Wiegand, DALI, DSI, MDIO, a servo, a stepper driver, Morse code, HDMI CEC, Microwire, a rotary encoder, an EM4100 tag, the DCF77 time signal, a WS2801 string, a MAX7219, TDM audio, an emulated DHT22, Qi, a PT2262 remote control, the Maple bus, PDI, GPIB, an SD card's command line with host and card both on the chip, Modbus, S/PDIF, USB Power Delivery, FlexRay and a parallel port. Where a protocol has a CRC or checksum the decoder checks it: CRC-32 in USB Power Delivery, the 24-bit CRC of FlexRay, CRC-16 in Modbus. They found a wrong checksum rule in the LIN program that the test written here shared. Eight older tests (SPI, I2C, the EEPROM emulator, 1-Wire, CAN, SWD, JTAG, low-speed USB) now show their pins to sigrok as well, so it reads 44 of the 47 protocols. Five run programs compiled from SystemVerilog: 1-Wire, a WS2812 LED string, DShot, DMX512, LIN and I2S among them, each read back by a decoder written from the protocol's rules. In `usb_full_speed_device` a USB host written from the specification (`tools/usb.py`) enumerates the chip twice, with its clock 0.25 % fast and 0.25 % slow and its two lines switching apart, and checks sync, stuffing, PIDs, CRCs, toggles and every turn-around; then it misbehaves in 14 ways, and sigrok's USB decoders, written by others for logic analysers, read the same wires and report the same nine control transfers: In `usb_keyboard` the same host enumerates the keyboard variant, reads its HID report descriptor and types from what endpoint 1 answers, and sigrok reads every report. Besides: the programs above against independent models, three protocols at once, on-chip self-test, trace trigger, record and replay |
| Gate level | the protocol tests run in CI on the netlist the layout flow produced, zero delay, for every layout since `1187b67`: 23 tests on 27 December, 26 on the layout of the second version of the RTL (`fef9f59`, 28 December), with the full-speed USB device enumerated by its host on the gates |
| Proofs, for every program and every input | The three things the architecture rests on are proved by k-induction, for runs of any length: the pick is the earliest ready thread, lowest id first (16-, 12- and 9-thread builds); an instruction reads the pins as they were at its own logical time; a pin does at its time plus the latency what the strongest order for it says, whatever order the orders were issued in. Also that the late flag is raised exactly when one of these could not be kept, that a delay which follows a line (`sync`) gives the time its definition gives, and that the host FIFOs lose, add and reorder nothing. **Every instruction does what the manual says**: the instruction set is written out a second time as a specification that follows the reference model line for line, and the chip agrees with it for every instruction word and every state, on registers, flags, loop counter, next pc, CRC, line state, pin orders, FIFOs, trace records and memory (sixteen proofs, one per opcode). **The pipeline cannot be seen**: every instruction executed is the word at its thread's pc and finds the thread as its last instruction left it, through wrong guesses, refetches and other threads. A wait resumes at the first moment at or after its time at which the pin shows what it waits for. The ancestry of threads is a forest with nobody dead in it (proved for a six-thread build; sixteen is beyond the solver). 31 proofs in all; they were tested by planting 76 faults, and none still passes. What is not proved is listed in [formal/README.md](formal/README.md) |
| Lockstep with the reference model | 100,000 random programs on the RTL as it now stands (27 December): 9.1 million instructions compared one by one, 91 million cycles of pins, 4.0 million trace records, no difference. CI repeats 20,000 on every push at 16 and at 12 threads. Twice the test has found something: on 25 December a real bug in how an ending thread wakes a joining parent, and on 27 December that a thread 32 cycles behind loses its turn without the late flag saying so. Both are fixed and the test was rebuilt around what it had missed. A third finding, the same evening, was a limit and not a fault: the host's memory reads wait while the trace writes in every cycle ([docs/VERIFICATION.md](docs/VERIFICATION.md), [docs/TRACE.md](docs/TRACE.md)) |
| Planted bugs, random (`tools/mutate.py`) | 26 of 40 caught by lockstep on 28 December, on the present RTL. Of the 14 missed, 9 cannot change what a program does (most are in the guess at a thread's next word), 3 are in what the host reads from the trace memory, 1 is a kill in mid-run that the pipeline proof rejects, and 1 was real and missed by every test: a thread running on at the present instant when another could be due first. That rule is now proved ([docs/VERIFICATION.md](docs/VERIFICATION.md)). The run of 27 December on the first version: 33 of 40 |
| Planted bugs, aimed at fork, cut, join, end, the late flag and the delay that follows a line (`tools/planted.py`) | 28 of 28 caught, each within 400 random programs (rerun 28 December on the present RTL) |
| Cells | 4,217 flip-flops and two 512x32 SRAMs. 28,602 cells (454,304 um2) as the layout flow synthesises it, 36,411 (548,889 um2) once it has added buffers and the clock tree; about 294,000 transistors of logic and 197,000 in the memory cells ([docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)) |
| SystemVerilog compiler (`tools/mosv.py`): the source in Icarus Verilog, the compiled code in the model and on the RTL | the programs in `sv/` identical in every cycle in all three (28 of the 29, on 34 stimuli; the DHT22 needs a reader on the line and is run on the chip only); 2,000 random programs (forks, tasks in frames, background branches, bus pins): 1,131 identical in all three, 0 mismatches, 249 identical but more work at one time than the chip can do on time (and reported so), 78 set aside as ambiguous in Verilog, 542 refused by the compiler ([docs/COMPILER.md](docs/COMPILER.md)) |
| Layout | **The full 16-thread build passes every check in CI** (first on 27 December with commit `2ffdfeb`; the RTL as it stands with `24e3524`, the settings as they stand with `b066b3b`): the layout flow with zero routing violations, LVS, antenna, hold at all three corners and setup at the typical one; the Tiny Tapeout precheck (DRC on the final GDS); and the protocol tests on the flow's own gate-level netlist (23 of 23). The flow is deterministic, so this layout repeats. It does not have much room around it: over three sweeps with one setting changed in each, 3 of the 15 neighbouring 16-thread layouts failed to route (all six with 14 or 12 threads passed). They are in [docs/LAYOUT.md](docs/LAYOUT.md), with every other run |
| Speed, measured on routed layouts with extracted wires | The layout of this branch is the 14-thread build: **97.4 MHz at the typical corner (1.2 V, 25 C), 61.4 MHz at the slow corner (1.08 V, 125 C), 150.8 MHz at the fast one**, hold met at all three, routed without violations (sweep run `t14` of 28 December; its settings are now in `src/config.json`, and their run through the precheck and the gate-level tests is under way). So the 60 MHz clock of the demo board is met at every corner, at the slow one by 0.3 ns. Sixteen threads with the same RTL reach 82.9 / 52.7 / 124.6 MHz (run `m4`, which has passed the precheck), or 84.4 / 53.6 / 128.7 with more asked of timing repair (`m8`). The layout in `main`, which has been through every check, is the first version of the RTL with 16 threads at 72.5 / 44.8 / 112.8 MHz. The gain came from reading the slowest paths cell by cell: timing repair had been working from wire estimates several ns too kind and had left a third of the worst path in five undersized cells; asked for more slack than the check needs, it sizes them ([docs/LAYOUT.md](docs/LAYOUT.md)) |

The reference model (`tools/golden.py`) is deliberately not a model of the pipeline. It is an ideal machine that runs every thread instantly. Agreement with it is the claim that scheduling is invisible. [docs/VERIFICATION.md](docs/VERIFICATION.md) has the method and what it found.

**On area.** The two SRAMs take 13 % of the tile and the cells of the 16-thread build half of the rest once the layout flow has added its buffers. Signals have three routing layers and only one of them is horizontal, so wire, not cell area, is what runs out: the global router plans 3.5 m of it (2.6 m once the detailed router has drawn it) and uses more than half of every horizontal track there is. It routes when the global router is offered 90 % of that layer and not when it is offered 80 %. The thread count is a build option (9 to 16); 12 threads need 2.9 m planned and 2.2 m drawn. Both sizes pass every test.

![Floorplan to scale: the two memories side by side on the bottom edge, standard cells in the rest](docs/img/floorplan.svg)

## Known limits

- A pin reacts to a pin in about latency + 4 cycles. The SPI target is tested at 1.9 MHz, the controller at 2.5 MHz.
- USB: the full-speed device has the control endpoint and one interrupt endpoint to the host (the keyboard). There is no endpoint that takes data from the host other than control transfers, no suspend and resume, and no host role. Low speed is at packet level.
- CAN: standard identifiers and data frames only. The receiver times a whole frame from its first edge and does not resynchronise, so the two clocks may differ by 0.15 %; there are no error frames, and a disturbed frame is simply sent again. Two transmitters and a receiver on one chip are as much as the one processor serves on time: when both transmitters start a frame in the same cycle, one thread runs 30 cycles behind its own time, one short of the late flag.
- SWD: the wire protocol. What is read and written is up to the host.
- Threads that become ready at the same instant run in thread-number order.
- The trace memory is 512 records. A fast bus is captured as a ring and read out afterwards.

## Run it

```
sh sim/build.sh && python3 tools/lockstep.py 6000 any-seed  # needs verilator
cd test && pip install -r requirements.txt && make          # needs iverilog
python3 tools/moasm.py fw/uart.s -l                         # listing and latency bound
python3 tools/mosv.py sv/uart.sv                            # SystemVerilog to Moirai assembly
python3 tools/svtest.py && python3 tools/svfuzz.py 300      # the compiler: Icarus Verilog, the model, and the RTL if sim/ is built
sh syn/synth.sh                                             # needs yosys, OpenSTA and the IHP PDK
```

[How it works, down to the transistors](docs/HOW_IT_WORKS.md) · [Instruction set](docs/ISA.md) · [SystemVerilog compiler](docs/COMPILER.md) · [Trace and data memory](docs/TRACE.md) · [Verification](docs/VERIFICATION.md) · [Host port](docs/info.md) · [Plan](PLAN.md)
