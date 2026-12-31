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

The newest and fastest is a full-speed USB device, which with one more endpoint is a keyboard: [docs/USB.md](docs/USB.md). All forty-eight protocols, and the forty-five of them that are judged by decoders nobody here wrote: [docs/PROTOCOLS.md](docs/PROTOCOLS.md).

| Program | Words | |
|---|---|---|
| `uart.s` | 19 | full duplex: 115200 baud, and as far as 8.57 Mbaud both ways at once and 12 Mbaud one way at a time |
| `spi.s`, `spi_target.s` | 16, 16 | all four modes; a target that CS can cut off at any bit, at 5 MHz |
| `spi_fast.s` | 36 | an SPI controller at 10 MHz: it reads each answer two bits after asking |
| `flash.s` | 50 | the chip as a 25-series SPI flash memory, read only, a kilobyte from data memory: READ, RDID, RDSR at 4 MHz |
| `i2c.s`, `i2c_target.s` | 67, 39 | clock stretching with a timeout; repeated START, abort in mid-byte |
| `eeprom.s` | 51 | a 24C02-style EEPROM, contents in data memory |
| `eth.s` | 133 | 10BASE-T: Manchester, preamble, FCS made and checked, 1518-byte frames, sent as the host hands them over or from data memory |
| `usb_ls.s` | 94 | low-speed USB packets: NRZI, bit stuffing, CRC16, clock recovery |
| `usb_fs.s` | 264 | a full-speed USB device, 12 Mbit/s, five clock cycles to the bit: it is reset, enumerated, addressed and configured by a host (SETUP, IN, OUT, NAK, STALL, descriptors from data memory), answering 4.9 to 5.4 bit times after each packet; two instructions to the bit when receiving |
| `usb_kbd.s` | 325 | the same device with an interrupt endpoint: a USB keyboard. The board's computer hands it key reports; a host enumerates it, reads its HID report descriptor, types "Moirai" from what endpoint 1 answers, and sets its lamps (data from the host, in a control transfer) |
| `usbpd.s` | 129 | USB Power Delivery on the CC wire: biphase-mark, 4b5b symbols, CRC-32; two threads, one pumping bits and one feeding it symbols from a table |
| `flexray.s` | 40 | FlexRay frames at 10 Mbit/s, six clock cycles to the bit, with the 24-bit frame CRC |
| `spdif.s` | 53 | S/PDIF stereo audio, biphase-mark at 6 Mbit/s of cells, preambles and parity |
| `maple.s`, `qi.s`, `pdi.s` | 46, 41, 22 | the Dreamcast's Maple bus (two lines that swap clock and data); Qi wireless-charging packets; the AVR XMEGA programming interface |
| `sdcard.s` | 130 | an SD card's command line, both ends: a host thread and a card thread in two frames, each with its own CRC-7 |
| `gpib.s`, `modbus.s`, `parallel.s` | 15, 28, 6 | IEEE-488 with its three-wire handshake; Modbus RTU with CRC-16; a parallel port with strobe |
| `can.s` | 159 | CAN 2.0A at 500 kbit/s: transmitter with arbitration and retry, receiver with CRC check and acknowledge; stuffing and CRC-15 by the chip's bit engine |
| `swd.s` | 111 | ARM Serial Wire Debug host: line reset, requests, ACK, turnarounds, parity |
| `qspi.s` | 36 | quad SPI flash read, four data lines, at 10 MHz: 40 Mbit/s |
| `jtag.s` | 14 | JTAG controller: any TMS/TDI sequence, TDO back |
| `ps2.s` | 41 | PS/2 host, both directions, parity checked |
| `autobaud.s` | 34 | finds the baud rate by racing four receivers |
| `trig_nack.s` | 12 | a trace trigger |
| `loop.s` | 11 | measures the way round a pin: a program sees its own write the latency plus four cycles later |
| `sv/*.sv` | 10 to 82 | compiled from SystemVerilog: UART, SPI, I2C, 1-Wire, WS2812 LED string, pulse-width meter, baud-rate race, and since 28 December DShot600 (27 words), DMX512 (17), a LIN master with parity and checksum (72), an I2S transmitter (48), and eighteen more that [docs/PROTOCOLS.md](docs/PROTOCOLS.md) lists, from infrared remote controls to an emulated DHT22 sensor |

The hand-written ones are more than 1,500 words together and the program memory holds 512, so the host loads the set it wants; a load is a few milliseconds over the host port.

### How fast

The clock is 60 MHz and the chip runs one instruction in each cycle, whatever the number of threads. The fastest of each kind, as tested:

| | Rate | Clock cycles | Test |
|---|---|---|---|
| Quad SPI flash, read | 40 Mbit/s (10 MHz, four lines) | 6 to the clock | `quad_spi_flash` |
| USB device, full speed | 12 Mbit/s, with a host whose clock is off by what the specification allows | 5 to the bit | `usb_full_speed_device`, `usb_keyboard` |
| UART, one direction at a time | 12 Mbaud | 5 to the bit | `uart_fast` |
| 10BASE-T Ethernet, sending and receiving | 10 Mbit/s | 3 to the half bit | `ethernet_10base_t` |
| SPI controller | 10 MHz | 6 to the bit | `spi_at_10_mhz` |
| UART, both directions at once | 8.57 Mbaud | 7 to the bit | `uart_fast` |
| SPI target | 5 MHz | 12 to the bit | `spi_target` |
| SPI flash memory, emulated | 4 MHz | 15 to the bit | `spi_flash_emulator` |

What sends runs at a few cycles to the bit. What must answer a pin takes latency + 4 cycles to do it, nine at the least, and that sets the last two rows ([Known limits](#known-limits)).

The clock itself sets the rest, and the chip reaches it: a pulse one cycle long, a 30 MHz square wave, 32 bits at one to a cycle (60 Mbit/s) and 1024 bits from the data memory at 30 Mbit/s (`an_edge_every_clock`). [docs/LIMITS.md](docs/LIMITS.md) takes the four things that bound a chip in this slot (the clock, the sampling of inputs, one instruction a clock, the area) and says how near this one is to each.

## Status

Simulation, synthesis and layout. Nothing on silicon or an FPGA.

| Check | Result |
|---|---|
| Protocols at the chip's pins (`test/`) | 35 tests, all passing on the RTL and on the netlist of the layout, with its buffers, clock tree and hold cells (30 December): the full-speed USB device, the USB keyboard and its lamps, the 10 MHz SPI controller, the SPI target at 5 MHz, the flash memory emulator, the UART at 6 to 12 Mbaud and the quad SPI read at 40 Mbit/s among them. In `decoded_by_sigrok`, thirty-six entries are judged by sigrok's decoders, written by others for logic analysers: UART, MIDI, WS2812, DMX512, LIN, I2S, NEC, RC-5 and RC-6 infrared, Wiegand, DALI, DSI, MDIO, a servo, a stepper driver, Morse code, HDMI CEC, Microwire, a rotary encoder, an EM4100 tag, the DCF77 time signal, a WS2801 string, a MAX7219, TDM audio, an emulated DHT22, Qi, a PT2262 remote control, the Maple bus, PDI, GPIB, an SD card's command line with host and card both on the chip, Modbus, S/PDIF, USB Power Delivery, FlexRay and a parallel port. Where a protocol has a CRC or checksum the decoder checks it: CRC-32 in USB Power Delivery, the 24-bit CRC of FlexRay, CRC-16 in Modbus. They found a wrong checksum rule in the LIN program that the test written here shared. Eight older tests (SPI, I2C, the EEPROM emulator, 1-Wire, CAN, SWD, JTAG, low-speed USB) now show their pins to sigrok as well, so it reads 44 of the 47 protocols. Five run programs compiled from SystemVerilog: 1-Wire, a WS2812 LED string, DShot, DMX512, LIN and I2S among them, each read back by a decoder written from the protocol's rules. In `usb_full_speed_device` a USB host written from the specification (`tools/usb.py`) enumerates the chip twice, with its clock 0.25 % fast and 0.25 % slow and its two lines switching apart, and checks sync, stuffing, PIDs, CRCs, toggles and every turn-around; then it misbehaves in 14 ways, and sigrok's USB decoders, written by others for logic analysers, read the same wires and report the same nine control transfers: In `usb_keyboard` the same host enumerates the keyboard variant, reads its HID report descriptor and types from what endpoint 1 answers, and sigrok reads every report. Besides: the programs above against independent models, three protocols at once, on-chip self-test, trace trigger, record and replay, and the host port itself: a memory read while the trace writes in every cycle, and every way the port can lose something, each answered by its flag |
| The demo board's side (`board/`) | A driver for the host port, the glue to the Tiny Tapeout demo board and an eight-step script for the first power-on, all for MicroPython on the board's RP2. The test `bring_up` runs the driver and the script unchanged against the chip: all eight steps pass, and with the board broken 38 ways (each pad, output and input stuck low and stuck high) the step that tries the pins fails every time and names the right pins. The same files, answered from the record of that run, make the same 190 calls with the same results under MicroPython (1.26 in CI, 1.22 here). Nothing of it has run on a board ([board/README.md](board/README.md)). |
| Gate level | the protocol tests run in CI on the netlist the layout flow produced, zero delay, for every layout since `1187b67`: 23 tests on 27 December, 26 on the layout of the second version of the RTL (`fef9f59`), 27 on its 16-thread layout (`9508406`), and all 30 on the 14-thread layouts of 28 December, the one that is submitted among them, with the full-speed USB device and the keyboard enumerated by their host on the gates. Since 31 December the same 35 tests also run on that netlist **with the layout's delays** in place, every cell's and every wire's, at the slow corner and at the fast one, at 60 MHz: all 35 pass at both. And the netlist is **proved to be the RTL**: the two machines side by side, the same inputs for ever, and no output of the chip or pin of a memory can differ (ABC's signal correspondence, 39 minutes; 24 planted faults of 24 found; [docs/VERIFICATION.md](docs/VERIFICATION.md), section 5) |
| Proofs, for every program and every input | The three things the architecture rests on are proved by k-induction, for runs of any length: the pick is the earliest ready thread, lowest id first (14-, 16-, 12- and 9-thread builds); an instruction reads the pins as they were at its own logical time; a pin does at its time plus the latency what the strongest order for it says, whatever order the orders were issued in. Also that the late flag is raised exactly when one of these could not be kept, that a delay which follows a line (`sync`) gives the time its definition gives, and that the host FIFOs lose, add and reorder nothing. **Every instruction does what the manual says**: the instruction set is written out a second time as a specification that follows the reference model line for line, and the chip agrees with it for every instruction word and every state, on registers, flags, loop counter, next pc, CRC, line state, pin orders, FIFOs, trace records and memory (sixteen proofs, one per opcode, and one for an instruction that does not take effect). **The pipeline cannot be seen**: every instruction executed is the word at its thread's pc and finds the thread as its last instruction left it, through wrong guesses, refetches and other threads. A wait resumes at the first moment at or after its time at which the pin shows what it waits for. **Families**: the ancestry of threads is a forest with nobody dead in it, for the 14 threads that are laid out and for 16, proved a thread at a time; and `spin`, `cut`, `usurp`, `join` and `end` do to it what the manual says, so a thread that waits for its descendants is never left waiting. **The trace and data memory**: every word is what its writers left there, for a thread and for the host, and no record is lost without a flag. **The host port**: every byte written has its effect exactly once, every byte read is the one the protocol names, and a read that came before its word or a write that could not be kept raises a flag. 63 proofs in all, 30 of them the family statements for one thread each; they were tested by planting 138 faults, and none still passes. And one proof of another kind: when the kernel's write-back was rebuilt for speed on 28 December, the old and the new kernel were shown to be the same machine, every register and every output equal one clock after equal states (`formal/same.sh`). Twice a planted fault showed that a proof proved nothing, and the proof was mended ([docs/VERIFICATION.md](docs/VERIFICATION.md)). What is not proved is listed in [formal/README.md](formal/README.md) |
| Never late, for every input (`formal/late/`) | For three programs, each alone, the late flag is proved to stay down whatever arrives: the SPI target for any clock of 4 cycles or more to the bit (15 MHz) at latency 6, the UART in both directions, its receive pin and the host free, at latency 15 for every bit time of 18 cycles or more (3.3 Mbaud), the SPI controller at latency 11 for every half bit of 12 or more; and each is found late with one number less. The kernel's RTL itself is searched, in three-valued simulation, through every state it can reach (131,000, 65,000 and 1,500 of them; 593,000 for the UART with nothing left open); the three facts that make that finite are proved by ABC, and 60,000 random cycles per case in Icarus Verilog stay inside the visited states with every register equal. Two findings: the UART's 15 was news, its tests run at 10; and the UART and the SPI controller together can be late at any latency, if the host starts the second in the wrong cycle ([formal/README.md](formal/README.md)) |
| Lockstep with the reference model | 100,000 random programs on the RTL as it now stands (28 December, 14 threads): 8.5 million instructions compared one by one, 76 million cycles of pins, 5.3 million trace records, no difference. CI repeats 20,000 on every push at 14, 16 and 12 threads. Twice the test has found something: on 25 December a real bug in how an ending thread wakes a joining parent, and on 27 December that a thread 32 cycles behind loses its turn without the late flag saying so. Both are fixed and the test was rebuilt around what it had missed. A third finding, the same evening, was a limit and not a fault: the host's memory reads wait while the trace writes in every cycle, and the host was not told. Since 28 December it is: a word that was sent before it arrived raises a flag and is read again ([docs/VERIFICATION.md](docs/VERIFICATION.md), [docs/TRACE.md](docs/TRACE.md)) |
| What lockstep reaches (`sim/coverage.sh`, in CI) | 126 of 130 lines and 181 of 188 branches of the kernel and the trace memory, and 93.2 % of their signal bits both ways. Every line and branch not reached is one only the host can take, or is worked out at build time, and is listed with what covers it instead. The first count found two holes in the random programs (all lay in the first 64 words; four inputs never moved), now closed. |
| Planted bugs, random (`tools/mutate.py`) | 26 of the 31 that can change what a program does were caught by lockstep on 28 December, on the present RTL (40 were planted; 9 of them change nothing a program can see, most being in the guess at a thread's next word). The 5 that got through: 3 are in what the host reads from the trace memory, which lockstep does not look at, 1 is a kill in mid-run that the pipeline proof rejects, and 1 was real and missed by every test: a thread running on at the present instant when another could be due first. That rule is now proved ([docs/VERIFICATION.md](docs/VERIFICATION.md)). The run of 27 December on the first version: 33 of 40 |
| Planted bugs, aimed at fork, cut, join, end, the late flag and the delay that follows a line (`tools/planted.py`) | 28 of 28 caught, each within 400 random programs (rerun 28 December on the present RTL) |
| Cells | 4,125 flip-flops and two 512x32 SRAMs in the 14-thread build that is laid out. 28,447 cells (460,295 um2) as the layout flow synthesises it, 38,572 (597,758 um2) once it has added buffers and the clock tree; about 301,000 transistors of logic and 197,000 in the memory cells ([docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)). Sixteen threads are 156 flip-flops more |
| SystemVerilog compiler (`tools/mosv.py`): the source in Icarus Verilog, the compiled code in the model and on the RTL | the programs in `sv/` identical in every cycle in all three (28 of the 29, on 34 stimuli; the DHT22 needs a reader on the line and is run on the chip only); 2,000 random programs (forks, tasks in frames, background branches, bus pins): 1,138 identical in all three, 0 mismatches, 234 identical but more work at one time than the chip can do on time (and reported so), 77 set aside as ambiguous in Verilog, 551 refused by the compiler. CI runs 600 more with a new seed on every push; on 28 December one of those found a program the compiler should have refused and did not, and the check that missed it was mended ([docs/COMPILER.md](docs/COMPILER.md)) |
| Layout | **The build that is submitted, 14 threads, passes every check in CI** (30 December): the layout flow with zero routing violations, LVS, antenna, setup and hold at all three corners; the Tiny Tapeout precheck (DRC on the final GDS); the 35 tests on the flow's own gate-level netlist, at zero delay and with the delays of the slow and the fast corner; and a proof that this netlist is the RTL. Every power shape of the finished layout is connected, the memories included (OpenROAD's check and a look into the memory macro's own layout). The flow's estimate of the power is 21 mW at 60 MHz, and with that current the supply sags by at most 2.7 mV between the power stripes and any cell. The flow is deterministic, so this layout repeats: it has, cell for cell. More than a hundred other layouts were run between 28 and 30 December, each with a setting, the synthesis recipe or the kernel's structure changed; what they say about how much of a layout's speed is chosen and how much is drawn is in [docs/LAYOUT.md](docs/LAYOUT.md). The 16-thread build passed the same checks with the earlier settings but does not fit with the present ones |
| Speed, measured on routed layouts with extracted wires | **111.3 MHz at the typical corner (1.2 V, 25 C), 69.3 MHz at the slow corner (1.08 V, 125 C), 166.2 MHz at the fast one**, hold met at all three with 0.16 ns to spare at the fast corner (30 December). So the 60 MHz clock of the demo board is met at every corner, at the slow one by 2.2 ns. One layout is one draw: timing repair works from estimated wires, and the routed layout comes out 2 to 5 ns below what it believed it had reached. This layout was chosen among eleven of the chip as it stands (the settings before it, with this one as a neighbour, gave 63.3), and said as a choice. Of its own ten neighbours nine finished and every one of them meets 60 MHz at the slow corner (61.3 to 68.7 MHz with 14 threads); one did not finish in the 330 minutes a job has, either time. The ten were laid out twice from the same sources and came out the same to the last digit both times. The layout of 28 December, of the chip before a review's two changes, was at 65.3 with neighbours from 58.5 to 72.6. Three things brought it here, each found by reading the slowest paths of a routed layout cell by cell: repair asked for more slack than the check needs, so that it sizes the cells its estimate thought were fine; synthesis that restructures the logic for depth and leaves buffering to the flow, 30 levels of logic in front of the kernel's registers instead of 45; and the kernel's write-back rebuilt so that the two decisions that are known late in a cycle choose values instead of enabling flip-flops, proved to be the same machine register for register. With the kernel as it was, four layouts of five with such synthesis did not route; with the rebuilt one nine of ten did. Sixteen threads reach 59.8 MHz at the slow corner at best, which is why the submitted build has 14. The first version of the RTL, with 16 threads, was at 72.5 / 44.8 / 112.8 MHz |

The reference model (`tools/golden.py`) is deliberately not a model of the pipeline. It is an ideal machine that runs every thread instantly. Agreement with it is the claim that scheduling is invisible. [docs/VERIFICATION.md](docs/VERIFICATION.md) has the method and what it found.

**On area.** The two SRAMs take 13 % of the tile and the cells of the 14-thread build 58 % of the rest once the layout flow has added its buffers. Signals have three routing layers and only one of them is horizontal, so wire, not cell area, is what runs out: the global router plans 3.4 m of it (2.7 m once the detailed router has drawn it) and uses 61 % of all the horizontal tracks there are. The thread count is a build option (9 to 16). Sixteen threads routed with the settings of 27 December, when the global router was offered 90 % of the horizontal layer and not when it was offered 80 %; with the present settings, which spend area on speed, their cells have no legal place. Both sizes pass every test, and the proofs whose logic depends on the number of threads are run for both.

![Floorplan to scale: the two memories side by side on the bottom edge, standard cells in the rest](docs/img/floorplan.svg)

## Known limits

- The latency is one number for the whole chip, set by the host: 1 to 16, and anything else is taken as the nearest of those. A program that must answer quickly and one that needs all sixteen slots cannot both have what they want. (A latency for each frame was built and verified on 29 December and is on the branch `rev2`, together with the cure for the limit below; the two together cost the layout about 10 MHz at the slow corner, and they are left out until it is known which of them does.)
- A thread that has fallen more than 31 cycles behind and asks for a delay longer than 31 cycles but shorter than its lag is put to wait for a time already past, and wakes when the 16-bit clock comes round again, 65,536 cycles later. The late flag is up by then, so nothing is hidden, but one overload becomes a hole of a millisecond.
- A pin reacts to a pin in latency + 4 cycles, nine at the least, so what has to answer an edge is slower than what only sends. The SPI target is tested at 5 MHz with latency 6: it puts the next bit out when it has seen the edge at which the controller reads, and so has a whole bit time to do it in, not half (until 28 December it answered the falling edge, and was tested at 1.9 MHz). The flash memory of `fw/flash.s`, which has to look a byte up as well, is tested at 4 MHz.
- Two threads that each have something to do in every bit need about seven cycles to the bit between them: the UART runs both ways at once at 8.57 Mbaud, and at 12 Mbaud (five cycles) only one way at a time. What only has to read an answer need not wait for it at all (the quad SPI read of `fw/qspi.s` does the same and takes 40 Mbit/s from a flash): the SPI controller of `fw/spi_fast.s` runs at 10 MHz, six cycles to the bit, and reads each answer two bit times after asking (the first SPI controller, `fw/spi.s`, waits, and is tested at 2.5 MHz).
- 10BASE-T is received at six samples to the bit. From a sender with a clock of its own that is enough for 100 ppm either way and edges up to 8 ns early or late (16 frames of 64 bytes, none lost); at 11 ns most frames are lost. The tolerance usually quoted for a 10BASE-T receiver is 13.5 ns, which has not been checked against the standard here and which six samples to the bit do not reach. A frame can be sent as the host hands its bytes over, 16 bytes ahead at most, or from data memory, where the host port has nothing to do while it is on the wire; a received frame and a frame to send share that memory.
- Nothing has run on hardware. The files for the demo board's computer are ready and tested as far as that goes without a board ([board/](board/README.md)). On an FPGA the chip would need an ECP5-85F or the like: 21,440 LUT4 and 4,156 flip-flops there, 29.8 MHz (`flow/fpga.sh`, the `fpga` workflow; no board, no pin file). At 24 MHz everything whose times are counted in cycles would run once its programs were assembled for that clock; full-speed USB and 10BASE-T need the 60.
- USB: the full-speed device has the control endpoint and one interrupt endpoint to the host (the keyboard). Data from the host is taken in control transfers (the keyboard's lamps); there is no endpoint of its own for it, no suspend and resume, and no host role. Low speed is at packet level.
- CAN: standard identifiers and data frames only. The receiver times a whole frame from its first edge and does not resynchronise, so the two clocks may differ by 0.15 %; there are no error frames, and a disturbed frame is simply sent again. Two transmitters and a receiver on one chip are as much as the one processor serves on time: when both transmitters start a frame in the same cycle, one thread runs 30 cycles behind its own time, one short of the late flag.
- SWD: the wire protocol. What is read and written is up to the host.
- Threads that become ready at the same instant run in thread-number order.
- The trace memory is 512 records. A fast bus is captured as a ring and read out afterwards.

## Run it

```
sh sim/build.sh && python3 tools/lockstep.py 6000 any-seed  # needs verilator
cd test && pip install -r requirements.txt && make          # needs iverilog
python3 tools/moasm.py fw/uart.s -l                         # listing and latency bound
micropython test/replay_bringup.py --board                  # the demo board's files under its interpreter, after make has run
python3 tools/mosv.py sv/uart.sv                            # SystemVerilog to Moirai assembly
python3 tools/svtest.py && python3 tools/svfuzz.py 300      # the compiler: Icarus Verilog, the model, and the RTL if sim/ is built
sh syn/synth.sh                                             # needs yosys, OpenSTA and the IHP PDK
python3 formal/lec.py netlist.v cells.lib                   # is a netlist the RTL? needs yosys and yosys-abc (formal/README.md)
```

[How it works, down to the transistors](docs/HOW_IT_WORKS.md) · [What bounds it](docs/LIMITS.md) · [Instruction set](docs/ISA.md) · [SystemVerilog compiler](docs/COMPILER.md) · [Trace and data memory](docs/TRACE.md) · [Verification](docs/VERIFICATION.md) · [Host port](docs/info.md) · [Plan](PLAN.md)
