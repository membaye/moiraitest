# Protocols

Forty-eight so far, as programs: the chip has no logic for any of them. Twenty-seven programs are assembly (`fw/`), twenty-nine are SystemVerilog compiled by `tools/mosv.py` (`sv/`); some protocols have both, and a few entries below are a device spoken to through a program that was already there (MIDI through the UART, a WS2801 string and a MAX7219 through SPI). Forty-five of the forty-eight are read by decoders nobody here wrote.

## Judged by decoders written by others

sigrok's protocol decoders were made for logic analysers and know nothing of this chip. `decoded_by_sigrok` in `test/test.py` runs each program on the chip, hands the decoder the levels of the pins, one sample per clock cycle, and compares what it reports with what the host sent (`tools/zoo.py` holds the table). The same programs go through the compiler's three-way comparison (`tools/svtest.py`: the source in Icarus Verilog, the compiled program in the reference model and on the RTL, identical in every cycle).

| Protocol | Program | Words | Run at | sigrok decoders |
|---|---|---|---|---|
| UART, 115200 baud, 8N1 | `sv/uart.sv` | 23 | real speed | `uart` |
| MIDI (a UART at 31,250 baud): note on, note off | `sv/uart.sv` | 23 | 1/10 of real time | `uart`, `midi` |
| WS2812 LED string, 800 kHz | `sv/ws2812.sv` | 10 | real speed | `rgb_led_ws281x` |
| DMX512 stage lighting, 250 kbit/s | `sv/dmx.sv` | 19 | real speed | `dmx512` |
| LIN 2 master, 19,200 bit/s: enhanced and classic checksum | `sv/lin.sv` | 79 | 1/10 of real time | `uart`, `lin` |
| I2S audio, 16-bit stereo | `sv/i2s.sv` | 48 | real speed | `i2s` |
| NEC infrared remote control | `sv/ir_nec.sv` | 57 | 1/844 of real time | `ir_nec` |
| Philips RC-5 infrared remote control | `sv/ir_rc5.sv` | 31 | 1/1,334 of real time | `ir_rc5` |
| Wiegand 26, card readers | `sv/wiegand.sv` | 109 | 1/300 of real time | `wiegand` |
| DALI lighting control: a broadcast command, a level for one lamp | `sv/dali.sv` | 26 | 1/500 of real time | `dali` |
| MDIO, Ethernet PHY management (clause 22), 2.5 MHz | `sv/mdio.sv` | 52 | real speed | `mdio` |
| Model servo: a pulse of 1 to 2 ms every 20 ms | `sv/servo.sv` | 27 | 1/59 of real time | `pwm` |
| Stepper driver: step and direction | `sv/stepper.sv` | 18 | real speed | `stepper_motor` |
| Morse code | `sv/morse.sv` | 21 | any speed | `morse` |
| HDMI CEC: a broadcast, and a message nobody acknowledges | `sv/cec.sv` | 50 | 1/600 of real time | `cec` |
| Microwire: a 93Cxx EEPROM is enabled and written | `sv/microwire.sv` | 47 | real speed | `microwire`, `eeprom93xx` |
| Rotary encoder, emulated: nine quarter steps one way, five back | `sv/quadrature.sv` | 33 | real speed | `graycode` |
| EM4100 proximity tag, emulated (125 kHz, 64 bits, Manchester) | `sv/em4100.sv` | 74 | 1/480 of real time | `em4100` |
| DCF77 time signal: 14:37 on Monday 28 December 2026 | `sv/dcf77.sv` | 96 | 1/600,000 of real time | `dcf77` |
| WS2801 LED string (clock and data), through the SPI program | `sv/spi.sv` | 19 | real speed | `spi`, `rgb_led_spi` |
| MAX7219 display driver, through the SPI program: four register writes | `sv/spi.sv` | 19 | real speed | `spi`, `max7219` |
| TDM audio: four channels of sixteen bits on one data line, 3 MHz bit clock | `sv/tdm.sv` | 59 | real speed | `tdm_audio` |
| Philips RC-6 infrared remote control (mode 0) | `sv/ir_rc6.sv` | 48 | 1/667 of real time | `ir_rc6` |
| AM2302 (DHT22) humidity and temperature sensor, emulated: 65.2 %, 35.1 degrees | `sv/dht22.sv` | 67 | 1/60 of real time | `am230x` |
| DSI lighting interface: three dimming levels | `sv/dsi.sv` | 20 | 1/1,000 of real time | `dsi` |
| Qi wireless charging, what the phone tells the pad (biphase, 2 kbit/s): four packets, parity and checksum made on the chip | `fw/qi.s` | 41 | 1/250 of real time | `qi` |
| PT2262 remote-control code (433 MHz socket switches): twelve three-state pins, sent four times | `sv/rc_switch.sv` | 55 | 1/2,100 of real time | `rc_encode` |
| Maple bus (Dreamcast controllers), 2 Mbit/s on two lines that swap the roles of clock and data: two frames, checksum made on the chip | `fw/maple.s` | 46 | real speed | `maple_bus` |
| PDI, the programming interface of AVR XMEGA chips, as the programmer: reset, guard time, the NVM key, a write | `fw/pdi.s` | 22 | real speed | `avr_pdi` |
| GPIB (IEEE-488) as controller and talker, with the three-wire handshake: address a listener, send it "*IDN?" | `fw/gpib.s` | 15 | real speed | `ieee488` |
| SD card command line, both ends on the chip: a host thread sends four commands, a card thread checks each CRC-7 and answers | `fw/sdcard.s` | 130 | real speed | `sdcard_sd` |
| Modbus RTU, 115,200 baud: two requests, each with the CRC the chip computes | `fw/modbus.s` | 28 | real speed | `uart`, `modbus` |
| S/PDIF digital audio (IEC 60958), biphase-mark at 6 Mbit/s of cells: 46,875 Hz stereo | `fw/spdif.s` | 53 | real speed | `spdif` |
| USB Power Delivery on the CC wire (biphase-mark, 4b5b, CRC-32): a source offers 5 V and 9 V, a sink asks for 9 V, and is acknowledged | `fw/usbpd.s` | 129 | real speed | `usb_power_delivery` |
| FlexRay, 10 Mbit/s (six clock cycles to the bit): two frames, each with the 24-bit CRC the chip computes | `fw/flexray.s` | 40 | real speed | `flexray` |
| Parallel port: eight data lines and a strobe, 5 MHz | `fw/parallel.s` | 6 | real speed | `parallel` |
| USB 2.0 full speed, a device a host can enumerate | `fw/usb_fs.s` | 264 | real speed | `usb_signalling`, `usb_packet`, `usb_request` ([USB.md](USB.md)) |
| The same as a keyboard: an interrupt endpoint, HID report descriptor, key reports from the board, lamps set by the host | `fw/usb_kbd.s` | 325 | real speed | `usb_signalling`, `usb_packet`, `usb_request` |

"Run at": a slow protocol is run faster than life in the test, or one frame would be millions of clock cycles. The program's time unit is a parameter; the test makes it small and tells sigrok a sample rate at which the same waveform is the real speed again. On a board the parameter keeps its default. All of these were added or first decoded on 28 December with `src/` untouched. With the eight in the next table, sigrok reads 44 of the 47 protocols.

### The fifteen of the second batch

Most of the first twenty-one are one thread putting out one waveform. The second batch (from TDM audio down in the table) was chosen to need more of the chip:

- **USB Power Delivery** is two threads that never speak to each other. One pumps bits onto the CC wire; the other looks up the next five-bit symbol in a table in data memory and leaves it in a register, four and a half cells before the pump comes for it. They agree because both count the same clock. The CRC-32 is the chip's: the message is run past the CRC unit on an internal wire as it comes from the host. sigrok reads "SRC: SOURCE CAP, [Fixed] 5V 3A, [Fixed] 9V 3A", "SNK: REQUEST", "GOOD CRC" and checks each CRC-32 itself.
- **FlexRay** is 10 Mbit/s, six clock cycles to the bit, with a byte start sequence between bytes and a 24-bit CRC that starts from 0xFEDCBA. The CRC unit starts from zeros or ones only, so it is first fed 24 bits, on an internal wire, that leave it at 0xFEDCBA (0x1624BB does). sigrok reports "Header CRC: OK" and "Frame CRC: OK" for both frames.
- **S/PDIF, USB Power Delivery and Qi** are biphase codes: every bit starts with a change, and a 1 has another in the middle. The chip's NRZI switch does that (a cell that begins with a change is NRZI's 0), so a bit is two `out` instructions and the program never knows the level of the line.
- **The Maple bus** has two lines that swap the roles of clock and data after every bit.
- **The SD card** is both ends of the wire on one chip. A host thread in one frame sends commands; a card thread in another, with its own registers and its own CRC unit, watches the clock, checks each command's CRC-7 bit by bit as it arrives (`inc`), and answers two clocks later; the host thread reads the answer and hands it to the host. sigrok names the four commands and three replies, and the CRCs it prints are the ones every SD card bring-up knows (0x95 for command 0, 0x87 for command 8 with argument 0x1AA).
- **GPIB** waits for pins: the three-wire handshake is two `@hi` waits and one `@lo`, and runs at whatever speed the listener answers.
- **PDI** has a clock that must never stop, so the program asks the host FIFO without waiting (`pop ... try`) in the low half of every idle clock period.
- **The DHT22** is the chip answering somebody: it waits for the reader's start pulse on an open-drain line and replies with humidity, temperature and their checksum.
- **Modbus** takes its CRC-16 from the CRC unit; **Qi** and **Maple** make parity and checksums in registers.

Three of the programs keep chains of instructions short by cutting one delay in two and doing the next byte's arithmetic between the halves (Qi, Maple, PDI). The chip's late flag showed where that was needed. In USB Power Delivery it was set twice: by forty instructions in a row while the symbol table was built, and then because both threads wanted the processor in the same cycle. The table now takes a breath after each entry, and one thread was moved half a cell.

Three things the decoders found that the tests written here had not, or could not have:

- **LIN.** The program put the identifier into the checksum of every frame. LIN 2 leaves it out for the diagnostic frames 60 and 61, and sigrok said "Checksum invalid" for frame 60. The decoder written here had made the same mistake, so program and test agreed. Both are corrected.
- **DMX512.** sigrok's decoder loses its place when one slot follows the last without any pause. The standard allows no pause, so the program was not wrong, but it now takes the length of the stop bits as a parameter, and the test asks for eight cycles more.
- **Qi.** The first version stopped after the stop bit of the checksum. A biphase bit ends with the edge that starts the next one, so the last bit was never finished, and sigrok reported every byte but the checksum and no packet at all. The program now makes one more edge. (USB Power Delivery's specification asks for the same edge in so many words; Qi's reader has to work it out.)

## Older tests, now read by sigrok as well

These have had models written here from the start: a device or a monitor that plays the other side. Since 28 December the same pins are recorded in those tests and shown to sigrok's decoders too, and the test fails if the two disagree.

| Protocol | Program | Words | Test | sigrok decoders |
|---|---|---|---|---|
| SPI controller, all four modes | `fw/spi.s` | 16 | `spi_all_modes` | `spi`, told each mode: both directions byte for byte |
| SPI controller at 10 MHz: each answer is read two bit times after it was asked for, since the way out to the pin and back is longer than a bit | `fw/spi_fast.s` | 36 | `spi_at_10_mhz` | `spi`: both directions byte for byte |
| I2C controller with clock stretching and a timeout | `fw/i2c.s` (67), `sv/i2c.sv` | 67 | `i2c_controller`, `i2c_from_systemverilog` | `i2c`: addresses, data, the refused address |
| A 24C02 EEPROM, emulated | `fw/eeprom.s` | 51 | `eeprom_emulator` | `i2c`, `eeprom24xx`: "Page write (addr=40, 4 bytes): DE AD BE EF", two sequential reads |
| 1-Wire controller | `sv/onewire.sv` | | `onewire_from_systemverilog` | `onewire_link`, `onewire_network`: reset and presence, Read ROM, the ROM, Match ROM |
| CAN 2.0A, 500 kbit/s: arbitration, stuffing, CRC-15, acknowledge | `fw/can.s` | 159 | `can_three_nodes` | `can`: identifier, length, data and acknowledge of seven frames, the unacknowledged one included |
| ARM Serial Wire Debug host | `fw/swd.s` | 111 | `swd_host` | `swd`: line reset, IDCODE 0x2ba01477, CTRL/STAT, SELECT |
| JTAG controller | `fw/jtag.s` | 14 | `jtag_controller` | `jtag`: the IDCODE from the data register, the instruction register |
| USB low speed: NRZI, stuffing, CRC16, clock recovery | `fw/usb_ls.s` | 94 | `usb_low_speed` | `usb_signalling`, `usb_packet`: three data packets |
| SPI target that chip select can cut off, at 1.9 and at 5 MHz, and with a clock that stops between bytes | `fw/spi_target.s` | 17 | `spi_target`, `a_latency_of_its_own` | `spi`: both directions byte for byte |
| A 25-series SPI flash memory, emulated at 4 MHz: a kilobyte in data memory, READ from even and odd addresses, RDID, RDSR | `fw/flash.s` | 50 | `spi_flash_emulator` | `spi`, `spiflash`: the identification, the status, and every read with its address and bytes |

## Checked only against models written here

| Protocol | Program | Words | Test | Why not sigrok |
|---|---|---|---|---|
| UART, full duplex (assembly); at 6 and 8.57 Mbaud both ways at once, at 12 Mbaud one way at a time | `fw/uart.s` | 19 | `uart_full_duplex`, `uart_fast` | the SystemVerilog UART is decoded above |
| I2C target | `fw/i2c_target.s` | 39 | `i2c_target` | not wired in yet |
| Quad SPI flash read at 10 MHz, 40 Mbit/s: each four bits are read three clocks after the edge that asked for them | `fw/qspi.s` | 36 | `quad_spi_flash` | its decoder reads one data line |
| 10BASE-T Ethernet: Manchester, preamble, FCS, 1518-byte frames, sent from the host's bytes as they come or from data memory (a frame that came in goes out again without leaving the chip); received from a sender whose clock is its own (100 ppm off either way, any phase, every edge up to 8 ns early or late) | `fw/eth.s` | 133 | `ethernet_10base_t` | sigrok has no decoder |
| PS/2 host, both directions | `fw/ps2.s` | 41 | `ps2_host` | its decoder counts the host holding the clock low as a bit |
| DShot600 | `sv/dshot.sv` | 27 | `four_more_from_systemverilog` | sigrok has no decoder |

## Adding one

Write the program in `sv/` (or `fw/`), add an entry to `tools/zoo.py` with what the host sends and what the decoder must report, and run `ZOO=name make` in `test/` with `COCOTB_TEST_FILTER=decoded_by_sigrok`. An entry can also say how fast the host feeds its bytes (`feed`), what the test does to the pads (`pads`, as for the DHT22's reader) and what the other end of the wires does in every cycle (`device`, as for the GPIB listener). `sigrok-cli -P name --show` lists a decoder's channels and options.
