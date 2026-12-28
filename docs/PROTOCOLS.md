# Protocols

Twenty-seven so far, as programs: the chip has no logic for any of them. Fifteen programs are assembly (`fw/`), twenty are SystemVerilog compiled by `tools/mosv.py` (`sv/`); some protocols have both.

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
| USB 2.0 full speed, a device a host can enumerate | `fw/usb_fs.s` | 264 | real speed | `usb_signalling`, `usb_packet`, `usb_request` ([USB.md](USB.md)) |

"Run at": a slow protocol is run faster than life in the test, or one frame would be millions of clock cycles. The program's time unit is a parameter; the test makes it small and tells sigrok a sample rate at which the same waveform is the real speed again. On a board the parameter keeps its default. All fifteen were added or first decoded on 28 December with `src/` untouched.

Two things the decoders found that the tests written here had not:

- **LIN.** The program put the identifier into the checksum of every frame. LIN 2 leaves it out for the diagnostic frames 60 and 61, and sigrok said "Checksum invalid" for frame 60. The decoder written here had made the same mistake, so program and test agreed. Both are corrected.
- **DMX512.** sigrok's decoder loses its place when one slot follows the last without any pause. The standard allows no pause, so the program was not wrong, but it now takes the length of the stop bits as a parameter, and the test asks for eight cycles more.

## Checked against models written here

| Protocol | Program | Words | Checked by |
|---|---|---|---|
| UART, full duplex | `fw/uart.s` | 19 | `uart_full_duplex` |
| SPI controller, all four modes; SPI target that chip select can cut off | `fw/spi.s`, `fw/spi_target.s`, `sv/spi.sv` | 16, 13 | `spi_all_modes`, `spi_target` |
| Quad SPI flash read | `fw/qspi.s` | 32 | `quad_spi_flash` |
| I2C controller with clock stretching and a timeout; target; a 24C02 EEPROM | `fw/i2c.s`, `fw/i2c_target.s`, `fw/eeprom.s`, `sv/i2c.sv` | 67, 39, 51 | `i2c_controller`, `i2c_target`, `eeprom_emulator` |
| 1-Wire controller | `sv/onewire.sv` | | `onewire_from_systemverilog` |
| 10BASE-T Ethernet: Manchester, preamble, FCS, 1518-byte frames | `fw/eth.s` | 88 | `ethernet_10base_t` |
| USB low speed: NRZI, stuffing, CRC16, clock recovery | `fw/usb_ls.s` | 94 | `usb_low_speed` |
| CAN 2.0A, 500 kbit/s: arbitration, stuffing, CRC-15, acknowledge | `fw/can.s` | 159 | `can_three_nodes` |
| ARM Serial Wire Debug host | `fw/swd.s` | 111 | `swd_host` |
| JTAG controller | `fw/jtag.s` | 14 | `jtag_controller` |
| PS/2 host, both directions | `fw/ps2.s` | 41 | `ps2_host` |
| DShot600 | `sv/dshot.sv` | 27 | `four_more_from_systemverilog` |

sigrok has decoders for most of these as well (`spi`, `i2c`, `eeprom24xx`, `onewire_link`, `can`, `swd`, `jtag`, `ps2`, `usb_signalling`). They are not wired in yet.

## Adding one

Write the program in `sv/` (or `fw/`), add an entry to `tools/zoo.py` with what the host sends and what the decoder must report, and run `ZOO=name make` in `test/` with `COCOTB_TEST_FILTER=decoded_by_sigrok`. `sigrok-cli -P name --show` lists a decoder's channels and options.
