# SPDX-License-Identifier: Apache-2.0
"""A stand-in for MicroPython's machine module on the demo board, for test/replay_bringup.py --board.
Its pins keep what is written to them; its buses answer from the record of the simulation, and check on the way
that board/board.py held the right chip select low and had put the inputs and pads where the script wanted them.
This is how the machine module is documented; it is not a board."""
REC = None          # the Record, set by the replay
ROLE = {}           # gpio -> name of the pin on the demo board
PINS = {}

class Pin:
    IN, OUT, OPEN_DRAIN, PULL_UP = 0, 1, 2, 1
    def __new__(cls, n, *a, **k):
        if n not in PINS:
            p = object.__new__(cls); p.n = n; p.v = 0; p.mode = None; p.flip = 0; PINS[n] = p
        return PINS[n]
    def __init__(self, n, mode=None, pull=None, value=None): self.init(mode, pull, value)
    def init(self, mode=None, pull=None, value=None):
        if mode is not None: self.mode = mode
        if value is not None: self.v = value
    def value(self, v=None):
        if v is None:
            if ROLE.get(self.n, '').startswith('uo_out'): self.flip ^= 1; return self.flip     # an output of the chip: it moves
            return self.v
        self.v = v

def level(name): return PINS[[n for n in ROLE if ROLE[n] == name][0]].v

class SoftSPI:
    def __init__(self, baudrate, polarity, phase, sck, mosi, miso):
        assert (polarity, phase) == (0, 0)
        self.names = [ROLE[p.n] for p in (sck, mosi, miso)]; self.tx = b''
        sck.mode = mosi.mode = Pin.OUT; miso.mode = Pin.IN; sck.v = 0
    def write_readinto(self, w, r):                                   # the host port
        assert self.names == ['ui_in5', 'ui_in6', 'uo_out7'] and level('ui_in7') == 0, 'the host port is SCK ui_in5, MOSI ui_in6, MISO uo_out7, CS ui_in7 low'
        got = REC.answer('xfer', [bytes(w)])
        for i in range(len(got)): r[i] = got[i]
    def write(self, buf):                                             # the flash's bus: pads 0-3
        assert self.names == ['uio0', 'uio1', 'uio2'] and level('uio3') == 0 and level('ui_in7') == 1
        self.tx = bytes(buf)
    def read(self, n, fill=0):
        assert level('uio3') == 0 and fill == 0xFF
        return REC.answer('spi.xfer', [self.tx, n])

class SoftI2C:
    def __init__(self, scl, sda, freq): assert [ROLE[scl.n], ROLE[sda.n]] == ['uio0', 'uio1'] and freq <= 100000
    def scan(self): return REC.answer('i2c.scan', [])
    def writeto_mem(self, dev, addr, data): REC.answer('i2c.write', [dev, addr, bytes(data)])
    def readfrom_mem(self, dev, addr, n): return REC.answer('i2c.read', [dev, addr, n])

def time_pulse_us(pin, level, timeout_us):
    return int(round(REC.answer('pulse', [int(ROLE[pin.n][6:]), level]) * 1000000))
