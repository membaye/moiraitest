# SPDX-License-Identifier: Apache-2.0
"""The Tiny Tapeout demo board around a Moirai, for MicroPython on the board's RP2.

    from board import Board
    from moirai import Moirai
    b = Board()                 # selects the project, clocks it at 60 MHz, resets it
    m = Moirai(b.xfer)
    m.ident()                   # 0x4e

    import bringup
    bringup.run(m, b)           # eight steps, each printed with what it found

The host port is on ui_in[5] (SCK), ui_in[6] (MOSI), ui_in[7] (CS, low active) and uo_out[7] (MISO).
Those are not pins of one of the RP2's SPI blocks, so the bytes are moved by machine.SoftSPI.
The far ends that bringup.py needs (an SPI and an I2C controller on the pads) are software too,
so that no step depends on which GPIO a pad is wired to.

This file has not run on a board: there is no chip yet.  What it calls in the board's SDK was read
from its source (TinyTapeout/tt-micropython-firmware, the v3 SDK).  The driver and the bring-up
steps that it carries are tested against the chip's logic in simulation.
"""
import time
import machine
from machine import Pin, SoftSPI, SoftI2C


class Board:
    def __init__(self, tt=None, hz=60000000, baud=250000, project='tt_um_moirai'):
        if tt is None:
            from ttboard.demoboard import DemoBoard
            tt = DemoBoard.get()
        from ttboard.mode import RPMode
        self.tt = tt
        tt.mode = RPMode.ASIC_RP_CONTROL            # the RP2 drives ui_in
        getattr(tt.shuttle, project).enable()
        tt.uio_oe_pico.value = 0                    # and leaves the pads alone
        tt.ui_in.value = 0x9F                       # CS high, SCK and MOSI low, inputs 8-12 high
        tt.clock_project_PWM(hz)
        tt.reset_project(True); time.sleep_ms(2)
        tt.reset_project(False); time.sleep_ms(2)
        p = tt.pins
        self.cs = p.ui_in7.raw_pin
        self.port = SoftSPI(baudrate=baud, polarity=0, phase=0,
                            sck=p.ui_in5.raw_pin, mosi=p.ui_in6.raw_pin, miso=p.uo_out7.raw_pin)
        self.cs.value(1)

    def xfer(self, data):
        """One transfer on the host port.  This is what Moirai() wants."""
        buf = bytearray(data)
        self.cs.value(0); self.port.write_readinto(buf, buf); self.cs.value(1)
        return buf

    # ---- what bringup.py asks of the board
    def uo(self):
        return int(self.tt.uo_out.value)

    def ui(self, v):
        p = self.tt.pins
        for k, pin in enumerate((p.ui_in0, p.ui_in1, p.ui_in2, p.ui_in3, p.ui_in4)):
            pin.raw_pin.value(v >> k & 1)

    def uio(self, v):
        if v is None:
            self.tt.uio_oe_pico.value = 0
        else:
            self.tt.uio_in.value = v; self.tt.uio_oe_pico.value = 0xFF

    def pulse(self, k, level):
        pin = getattr(self.tt.pins, 'uo_out%d' % k).raw_pin
        t0 = time.ticks_ms()
        while pin.value() == level:                 # a whole pulse: start from the other level
            if time.ticks_diff(time.ticks_ms(), t0) > 200: raise OSError('uo_out[%d] does not move' % k)
        us = machine.time_pulse_us(pin, level, 200000)
        if us < 0: raise OSError('uo_out[%d] does not move' % k)
        return us / 1000000

    def pad(self, k):
        """The RP2's GPIO number for pad k."""
        return getattr(self.tt.pins, 'uio%d' % k).gpio_num

    def spi(self, sck, mosi, miso, cs):
        return _Spi(self, sck, mosi, miso, cs)

    def i2c(self, scl, sda):
        return _I2c(self, scl, sda)


class _Spi:
    """An SPI controller on four pads, mode 0, 100 kHz."""
    def __init__(self, b, sck, mosi, miso, cs):
        self.pads = [Pin(b.pad(k)) for k in (sck, mosi, miso, cs)]
        self.cs = Pin(b.pad(cs), Pin.OUT, value=1)
        self.bus = SoftSPI(baudrate=100000, polarity=0, phase=0,
                           sck=Pin(b.pad(sck)), mosi=Pin(b.pad(mosi)), miso=Pin(b.pad(miso)))
        time.sleep_ms(1)

    def xfer(self, tx, n):
        self.cs.value(0); self.bus.write(tx); r = self.bus.read(n, 0xFF); self.cs.value(1)
        return r

    def close(self):
        for p in self.pads: p.init(Pin.IN)


class _I2c:
    """An I2C controller on two pads, 50 kHz, with the RP2's own pull-ups: the board has none on its pads."""
    def __init__(self, b, scl, sda):
        self.pads = [Pin(b.pad(scl), Pin.IN, Pin.PULL_UP), Pin(b.pad(sda), Pin.IN, Pin.PULL_UP)]
        self.bus = SoftI2C(scl=self.pads[0], sda=self.pads[1], freq=50000)
        time.sleep_ms(1)

    def scan(self):
        return self.bus.scan()

    def write(self, dev, addr, data):
        self.bus.writeto_mem(dev, addr, data)

    def read(self, dev, addr, n):
        return self.bus.readfrom_mem(dev, addr, n)

    def close(self):
        for p in self.pads: p.init(Pin.IN, None)
