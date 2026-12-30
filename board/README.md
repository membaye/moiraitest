# On the demo board

What the board's own computer (the RP2, running MicroPython with the Tiny Tapeout SDK) needs to use a Moirai: a driver for the host port, the glue to the board, and a script for the first power-on.

**None of this has run on a board. There is no chip yet.** What has been checked, and how, is in the last section.

| File | What it is |
|---|---|
| `moirai.py` | The host port as Python calls: load a program, start a thread, send and receive bytes, read and write the data memory, set up and read the trace. It needs one function from outside, an SPI transfer, and nothing else, so it runs the same under MicroPython and under Python on a PC. |
| `board.py` | The demo board: selects the project, clocks it at 60 MHz, resets it, and moves the host port's bytes with `machine.SoftSPI`. Also what `bringup.py` asks of a board (read the outputs, drive the inputs and pads, time a pulse, be an SPI or I2C controller on the pads). |
| `bringup.py` | Eight steps for a chip nobody has seen work, each leaning only on the ones before it. |
| `images.py` | The six programs `bringup.py` loads, assembled. Made by `tools/mkimage.py`; CI fails if it is not what the sources give. |
| `programs/` | The four of those programs that exist only for bring-up. The other two are `fw/flash.s` and `fw/eeprom.s`. |

## First power-on

Copy the four Python files to the board (`mpremote cp board/*.py :`), then at its prompt:

```python
from board import Board
from moirai import Moirai
import bringup
b = Board()                  # select tt_um_moirai, 60 MHz, reset
m = Moirai(b.xfer)
bringup.run(m, b)
```

In simulation this prints:

```
ident    ok    ID 4e, nothing running, four empty FIFOs
memory   ok    40 words written and read back
echo     ok    40 bytes through a thread and back
pins     ok    6 outputs, 5 inputs and 8 pads, each seen high and low, the pads in both directions
clock    ok    500.0 us high, 500.0 us low: 1 kHz from a 60 MHz clock; never more than 4 cycles behind
flash    ok    identified as C2 20 15, 39 bytes read at three addresses, 4 more after a change from the side
eeprom   ok    found at 50, 4 bytes written and read, 4 more that the board put in its memory
display  ok    one segment is going round the display, fifteen steps a second
8 of 8 steps passed
```

| Step | What works if it passes | If it fails, look at |
|---|---|---|
| `ident` | the chip is selected, powered, clocked and out of reset, and the host port's four wires are right | the project selection, the clock, `ui_in[7:5]` and `uo_out[7]` |
| `memory` | the data memory and the host's way into it | the memory macro, its supply |
| `echo` | program memory, a thread, a host FIFO, the trace memory, with no pin involved | the kernel itself |
| `pins` | every pin in every direction: 6 outputs, 5 inputs, 8 pads driven by the chip and by the board | the pin the message names |
| `clock` | the clock is 60 MHz and logical time is kept: a 500 µs pulse is 30,000 cycles | the clock source |
| `flash` | a real protocol with the chip answering edges: the board's SPI controller reads an emulated flash memory | timing at the pads |
| `eeprom` | open-drain pads and a slower bus with the chip as target: the board's I2C controller finds and uses an emulated EEPROM | the pull-ups (below) |
| `display` | the same thing for the eye: pins 8-13 are the six outer segments of the board's display | |

A failed step does not stop the rest.

The steps need no wiring: where a protocol has a far end, the RP2 is that far end, on the same pads, in software (`machine.SoftSPI`, `machine.SoftI2C`), so nothing depends on which GPIO a pad is wired to. The I2C step relies on the RP2's internal pull-ups, which are weak (50 kΩ or more); at 50 kHz that should do. If `eeprom` alone fails, put 4.7 kΩ from pads 0 and 1 to 3.3 V before suspecting the chip.

## Your own program

On a PC, assemble it into a module the board can import (the assembler itself does not run on the board: MicroPython's regular expressions are a subset):

```
python3 tools/mkimage.py -o my_images.py uart=fw/uart.s,BIT=521
```

On the board:

```python
from my_images import IMAGES
m.reset(); m.latency(10)
L = m.load_image(IMAGES['uart'])
m.go(L['uart'])
m.send(0, b'hello')          # goes out on uo_out[0] at 115200 baud
m.recv(0, 4)                 # four bytes that came in on ui_in[0]
m.flags(); m.lag()           # was anything late, and by how much at most
```

`moirai.py` raises `HostError` when the chip says it could not keep something the host sent, or when a program does not take or deliver its bytes.

## What has been checked

- **`moirai.py` and `bringup.py` against the chip's logic.** The test `bring_up` in `test/test.py` runs the two files unchanged against the simulated chip: their transfers go to the host port's pins, and the testbench is the board (it looks at the pins, and it is the SPI and I2C controller on the pads). All eight steps pass, on the RTL and on the netlist of the layout.
- **That the script can fail.** The same test then breaks the board 38 ways, one pin at a time (each of 8 pads, 6 outputs and 5 inputs stuck low, then stuck high). The `pins` step fails on all 38 and names the right group of pins each time.
- **The same files under MicroPython.** `test/replay_bringup.py` runs them under MicroPython (the Unix build: 1.26 in CI, 1.22 where it was written) with every transfer answered from the record the simulation made: the same 190 calls in the same order, the same eight results. That checks that the files mean under MicroPython what they mean under Python. The chip's side was checked where the record was made.
- **`board.py`, against stand-ins.** With `--board` the replay goes through `board.py` on stand-ins for `machine` and the SDK (`test/fake_board/`), which check that the right pins are the host port, that each chip select is low when and only when it should be, and that inputs and pads are driven as the script asked. This found one real mistake (an attribute that hid a method). The stand-ins are written from the SDK's source and MicroPython's documentation; they are not a board.

**Not checked:** anything on hardware. The SDK calls in `board.py` (`DemoBoard.get()`, `tt.shuttle.tt_um_moirai.enable()`, `clock_project_PWM`, `reset_project`, `tt.pins.*.raw_pin`, `uio_oe_pico`) were read from the source of `TinyTapeout/tt-micropython-firmware` as of December 2026 and may differ on the firmware that ships with the chips; whether `SoftI2C` keeps the pull-ups set before it; and the speed of `SoftSPI` on the RP2350, which only matters as time: 250 kHz asked, where the port allows 6 MHz.
