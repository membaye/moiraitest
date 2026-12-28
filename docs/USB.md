# A full-speed USB device

`fw/usb_fs.s` makes the chip a USB device at full speed: 12 Mbit/s, which at the board's 60 MHz clock is five clock cycles to the bit. A host resets it, reads its descriptors, gives it an address and configures it. It is a program like the others, 264 words; the chip has no USB logic.

## What it took

Two things were added to the chip for it on 28 December, both small and neither about USB:

- **`#rN sync`**, a delay that follows the line ([ISA.md](ISA.md)). A receiver takes its bit clock from the edges of the data. On a slow line a thread per edge does it; at five cycles to the bit there is no time for that, so the delay looks back one bit time for the last edge and measures from there. It uses only the past, so it is the same on the chip and in the reference model, and adds no state.
- **Pins 24 and 26**, each high when the two lines of a pair have been low for two cycles. That is USB's end of packet, and it lets the thread that owns the bus sleep until one.

With those, receiving is two instructions to the bit (`jrun` drops a stuffed bit; `in ... #r7 sync` samples, decodes NRZI, counts ones, feeds the CRC and keeps the clock), and sending is two as well.

## How it is built

- One **bus thread** reads every packet and answers it. The PID is never compared with anything: each of its bits is a branch, so after the fourth bit the thread stands in the code for that kind of packet.
- A token is checked with one comparison. Data memory holds, for each of the 128 addresses, the sixteen bits that follow the PID of a token to endpoint 0, CRC5 included; the request thread copies the right one into a register when the address changes.
- A data packet is as long as the host makes it. A **child** reads it, two bytes to a word of data memory, and the bus thread waits for pin 24 and cuts the child off. The bus thread is the older of the two, so if the end of packet and a sample fall on the same cycle, the cut comes first. (That order is the kernel's rule, and here a protocol depends on it.)
- The answer (ACK, NAK, STALL, or a data packet straight from data memory with its CRC16) starts 14 cycles after the bus thread saw the end of packet, which is 4.9 to 5.4 bit times after it on the wire. A device has 6.5.
- A **request thread** does the slow part: GET_DESCRIPTOR from a directory in data memory, SET_ADDRESS, SET_CONFIGURATION, STALL for the rest. It runs one or two instructions every 40 cycles on purpose. Until it has an answer ready, the bus thread says NAK, which is what NAK is for.
- A bus reset starts like a packet (D+ falls). Four bit times later the bus thread expects a PID and finds pin 24 high: address 0 again.

## What was hard

The kernel runs one instruction per cycle, and a thread that finishes a wait in the past needs three cycles to be chosen again if another thread is ready. At five cycles to the bit that leaves little room, and the first versions were late in three ways, each found by the late flag in simulation:

1. a second thread woke on every glitch where the two lines did not switch in the same cycle. Pin 24 now ignores a single cycle, in the chip;
2. the thread that noticed the end of packet was younger than the reader, so the reader took one more sample first and spoiled the CRC. The roles were swapped;
3. everything a thread does at one instant delays every later thread by that many cycles. The handlers were shortened (one comparison for a token) and the request thread slowed.

Measured on the RTL over twelve enumerations (1,080 answers) with different host clocks, skews and pauses: the largest lag of a `sync` delay was 9 cycles (11 is the limit at this bit time), of a pin write 10 (limit 15), of a wait 12 (limit 15 or 16). `MARGIN=1 make` in `test/` prints these for any test.

## Checked

`usb_full_speed_device` in `test/test.py`. The host is `tools/usb.py`, written from chapters 7 to 9 of the USB 2.0 specification: it sends packets with its own clock (0.25 % fast, 0.25 % slow, as the specification allows), its two lines switching up to 0.8 cycle apart, with pauses of 2 to 7 bit times, and reads the answers from the levels of the lines. It checks sync, stuffing, PID and its complement, CRC16, the data toggle, that every bit of the device lasts five cycles, the shape of the end of packet, that nobody drives the bus at the same time as it, and that every answer starts 2 to 6.5 bit times after the packet it answers. `USB_ROUNDS=n` adds n hosts with random clocks, skews and addresses.

The same wires are then shown to decoders nobody here wrote: sigrok's `usb_signalling`, `usb_packet` and `usb_request` (`tools/sigrok.py`), made for logic analysers. They report the nine control transfers of the enumeration, each acknowledged, with the descriptors byte for byte; the test compares them with what was loaded.

The first host then misbehaves (`usb.abuse`), and the device must not be moved: tokens for another address, for another endpoint, for address 0 and with a damaged CRC5 get no answer; a SETUP whose data has a damaged CRC16 gets no handshake and is taken when sent again; data packets for other devices pass by; a data packet the host does not acknowledge is sent again with the same toggle; a transfer dropped half way for a new SETUP is forgotten; GET_STATUS and a string that does not exist are answered with STALL, and the next SETUP clears it; a request and a descriptor full of ones cross the wire with their stuffed bits; a bus reset puts the device back at address 0, and the old address is silent. The device's address in that round is 0x7f, so every token to it carries a stuffed bit.

## Limits

- Endpoint 0 only, 8-byte packets. No endpoint for data yet.
- The inverted second half of a PID is not checked, nor the data toggle of what the host sends. The CRCs are.
- Simulated against a model of a host, on the RTL. Not yet on the gate-level netlist, on an FPGA, or against a real host.
- Needs latency 16 and a 60 MHz clock (48 MHz would be four cycles to the bit; not tried). The layout of 27 December reaches 72.5 MHz at the typical corner and 44.8 MHz at the slow one, so at 60 MHz this is for a typical chip at room temperature until the layout is faster.
- The pull-up that announces a full-speed device (1.5 kΩ from D+ to 3.3 V) is outside the chip.
