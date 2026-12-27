# SPDX-License-Identifier: Apache-2.0
"""Models of the other end of a bus, for the compiler's checks (tools/svtest.py) and the RTL tests (test/test.py).

Each is called once per clock cycle with the bus as it was the cycle before, {port name: level}, and returns the
levels it drives, 1 meaning released.  They are written from the protocols' timing diagrams, not from the programs
they test."""

class OneWireDevice:
    """A 1-Wire device that knows one command: 0x33, read ROM, answered with its eight ROM bytes.
    Times in clock cycles at 60 MHz."""
    US = 60
    def __init__(s, rom, us=60):
        s.US = us; s.rom = list(rom); s.prev = 1; s.low = 0; s.t = None; s.hold = 0; s.wait = 0
        s.state = 'idle'; s.n = 0; s.sh = 0; s.out = []; s.got = []; s.resets = 0
    def __call__(s, T, bus):
        v = bus['dq']; US = s.US; drive = 1
        if s.wait:                                     # after a reset: 30 us, then presence for 120 us
            s.wait -= 1
            if not s.wait: s.hold = 120 * US
        if s.hold: s.hold -= 1; drive = 0
        if not v: s.low += 1
        if v and not s.prev:                           # the line was let go
            if s.low >= 400 * US and not s.hold: s.wait = 30 * US; s.state = 'cmd'; s.n = s.sh = 0; s.resets += 1; s.t = None
            s.low = 0
        if not v and s.prev and not s.hold and not s.wait and s.state != 'idle':     # a slot starts
            s.t = 0
            if s.state == 'tx':
                if s.out and not s.out[0] >> s.n & 1: s.hold = 30 * US; drive = 0
        elif s.t is not None:
            s.t += 1
            if s.t == 30 * US:                         # the middle of the slot
                if s.state == 'cmd':
                    s.sh |= v << s.n; s.n += 1
                    if s.n == 8:
                        s.got.append(s.sh); s.n = s.sh = 0
                        if s.got[-1] == 0x33: s.state = 'tx'; s.out = list(s.rom)
                elif s.state == 'tx':
                    s.n += 1
                    if s.n == 8:
                        s.n = 0; s.out.pop(0)
                        if not s.out: s.state = 'idle'
                s.t = None
        s.prev = v
        return {'dq': drive}
