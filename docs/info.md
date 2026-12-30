## How it works

Moirai runs up to 14 threads that wait on edges and delays, like the event kernel of a Verilog simulator. Each thread keeps its own logical time. Inputs are read from a 16-cycle history and outputs are written to a 16-slot schedule, so pin timing does not depend on when a thread was given the processor. Threads can fork (`spin`), wait (`@pos`, `#n`) and kill (`cut`, `usurp`), which makes timeouts, START/STOP detection and clock recovery one or two instructions each.

A second memory records what happens, stamped with logical time: pin edges, what the chip drove, and what the threads decoded. It is the path for received data, a logic analyser that a thread can trigger, and data memory for the threads.

See `docs/ISA.md` and `docs/TRACE.md`.

## How to test

The host port is an SPI target (mode 0). Read at clk/10 or slower, 6 MHz with a 60 MHz clock: MISO changes three clocks after SCK falls, and at clk/8 that leaves the pad and the board one clock of the half period, which is too little to count on (in simulation, where wires take no time, clk/8 and clk/6 read correctly and clk/4 does not). Write-only streams work at clk/4. First byte `{write, address[6:0]}`. Multi-byte values are sent most significant byte first.

| Address | Write | Read |
|---|---|---|
| 00 | bit 0 kill all threads (and a start still waiting for a free one), bit 1 clear flags, bit 2 arm trace, bit 3 freeze trace, bit 4 empty trace | ID, 4E |
| 01 | latency, up to 16 | flags: late, no free thread, trace full, any thread, sig[3:0] |
| 02 | open-drain mask for uio | threads 7-0 active (03: 15-8) |
| 04 | start thread: `{frame, pc[8]}`, `pc[7:0]` | |
| 05 | trace setup: pin mask (2), drive mask (2), mode {marks, FIFO, wrap}, ring start (2), records after freeze (2) | |
| 06 | trace read pointer (2) | write pointer (2), read pointer (2), {write lost, word not ready, frozen, triggered, edge lost, full} |
| 07 | | largest lag seen |
| 08 | program memory: address (2), then 32-bit words | |
| 09 | memory words at the memory address | memory words at the memory address |
| 0A | memory address (2) | |
| 10-13 | host-to-thread FIFO | |
| 1C-1F | | FIFO bytes free |

Programs in `fw/` (assembly) and `sv/` (SystemVerilog, compiled by `tools/mosv.py`): UART, SPI controller and target, I2C controller, target and EEPROM, 10BASE-T Ethernet, low-speed USB packets, a full-speed USB device that a host can enumerate, CAN with arbitration, SWD host, JTAG, PS/2, quad SPI flash, 1-Wire, WS2812 LEDs, DShot600, DMX512, LIN, I2S, MIDI, NEC and RC-5 infrared, Wiegand, DALI, MDIO, servo and stepper signals, Morse, HDMI CEC, Microwire, a rotary encoder, an EM4100 tag, the DCF77 time signal, baud-rate detection.

On the demo board, `board/` has a driver for this port in MicroPython and a script that tries a new chip in eight steps (`board/README.md`). By hand: assemble `fw/uart.s`, load it at address 0, start pc 0, and write bytes to address 10. They appear on uo[0] at 115200 baud with a 60 MHz clock. Bytes received on ui[0] arrive as records: read the pointers at 06, read that many words at 09, then write the new read pointer to 06.

`uo[6]` is high when the trace memory has records to read or a flag is set (late, no free thread, a `sig`, trace full, or one of the host port's two below).

An SPI target cannot make its master wait, so the port says when it could not keep up. `word not ready`: a memory word was sent before the memory had delivered it (the trace and the threads use the memory first); set the memory address and read again. `write lost`: the host sent a byte to a full FIFO, a thread start while an earlier one was still waiting for a free thread, or a word on top of one that the memory had not taken yet. Both stay up until the flags are cleared (the first also until the memory address is set).

## External hardware

Pull-ups for I2C and 1-Wire. A line driver and comparator for 10BASE-T. A 1.5k pull-up on D- for low-speed USB. A CAN transceiver for a real CAN bus (two chips' open-drain pins tied together with a pull-up make a bus without one).
