# Protocols

Thirty-two so far, as programs: the chip has no logic for any of them. Fifteen programs are assembly (`fw/`), twenty-four are SystemVerilog compiled by `tools/mosv.py` (`sv/`); some protocols have both, and a few entries below are a device spoken to through a program that was already there (MIDI through the UART, a WS2801 string and a MAX7219 through SPI).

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
| USB 2.0 full speed, a device a host can enumerate | `fw/usb_fs.s` | 264 | real speed | `usb_signalling`, `usb_packet`, `usb_request` ([USB.md](USB.md)) |

"Run at": a slow protocol is run faster than life in the test, or one frame would be millions of clock cycles. The program's time unit is a parameter; the test makes it small and tells sigrok a sample rate at which the same waveform is the real speed again. On a board the parameter keeps its default. All of these were added or first decoded on 28 December with `src/` untouched. With the eight in the next table, sigrok reads 29 of the 32 protocols.

Two things the decoders found that the tests written here had not:

- **LIN.** The program put the identifier into the checksum of every frame. LIN 2 leaves it out for the diagnostic frames 60 and 61, and sigrok said "Checksum invalid" for frame 60. The decoder written here had made the same mistake, so program and test agreed. Both are corrected.
- **DMX512.** sigrok's decoder loses its place when one slot follows the last without any pause. The standard allows no pause, so the program was not wrong, but it now takes the length of the stop bits as a parameter, and the test asks for eight cycles more.

## Older tests, now read by sigrok as well

These have had models written here from the start: a device or a monitor that plays the other side. Since 28 December the same pins are recorded in those tests and shown to sigrok's decoders too, and the test fails if the two disagree.

| Protocol | Program | Words | Test | sigrok decoders |
|---|---|---|---|---|
| SPI controller, all four modes | `fw/spi.s` | 16 | `spi_all_modes` | `spi`, told each mode: both directions byte for byte |
| I2C controller with clock stretching and a timeout | `fw/i2c.s` (67), `sv/i2c.sv` | 67 | `i2c_controller`, `i2c_from_systemverilog` | `i2c`: addresses, data, the refused address |
| A 24C02 EEPROM, emulated | `fw/eeprom.s` | 51 | `eeprom_emulator` | `i2c`, `eeprom24xx`: "Page write (addr=40, 4 bytes): DE AD BE EF", two sequential reads |
| 1-Wire controller | `sv/onewire.sv` | | `onewire_from_systemverilog` | `onewire_link`, `onewire_network`: reset and presence, Read ROM, the ROM, Match ROM |
| CAN 2.0A, 500 kbit/s: arbitration, stuffing, CRC-15, acknowledge | `fw/can.s` | 159 | `can_three_nodes` | `can`: identifier, length, data and acknowledge of seven frames, the unacknowledged one included |
| ARM Serial Wire Debug host | `fw/swd.s` | 111 | `swd_host` | `swd`: line reset, IDCODE 0x2ba01477, CTRL/STAT, SELECT |
| JTAG controller | `fw/jtag.s` | 14 | `jtag_controller` | `jtag`: the IDCODE from the data register, the instruction register |
| USB low speed: NRZI, stuffing, CRC16, clock recovery | `fw/usb_ls.s` | 94 | `usb_low_speed` | `usb_signalling`, `usb_packet`: three data packets |

## Checked only against models written here

| Protocol | Program | Words | Test | Why not sigrok |
|---|---|---|---|---|
| UART, full duplex (assembly) | `fw/uart.s` | 19 | `uart_full_duplex` | the SystemVerilog UART is decoded above |
| SPI target that chip select can cut off | `fw/spi_target.s` | 13 | `spi_target` | not wired in yet |
| I2C target | `fw/i2c_target.s` | 39 | `i2c_target` | not wired in yet |
| Quad SPI flash read | `fw/qspi.s` | 32 | `quad_spi_flash` | its decoder reads one data line |
| 10BASE-T Ethernet: Manchester, preamble, FCS, 1518-byte frames | `fw/eth.s` | 88 | `ethernet_10base_t` | sigrok has no decoder |
| PS/2 host, both directions | `fw/ps2.s` | 41 | `ps2_host` | its decoder counts the host holding the clock low as a bit |
| DShot600 | `sv/dshot.sv` | 27 | `four_more_from_systemverilog` | sigrok has no decoder |

## Adding one

Write the program in `sv/` (or `fw/`), add an entry to `tools/zoo.py` with what the host sends and what the decoder must report, and run `ZOO=name make` in `test/` with `COCOTB_TEST_FILTER=decoded_by_sigrok`. `sigrok-cli -P name --show` lists a decoder's channels and options.
