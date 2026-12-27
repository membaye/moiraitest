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


# ---- CAN 2.0A, written from the frame format in the specification
def can_crc15(bits):
    c = 0
    for b in bits:
        top = c >> 14 & 1; c = c << 1 & 0x7fff
        if b ^ top: c ^= 0x4599
    return c

def can_bits(ident, data, spoil=None):
    """A frame as it goes over the bus: start bit to the end of frame, stuffed, the ACK slot left recessive.
    spoil: the number of a CRC bit to send wrong."""
    body = [0] + [ident >> k & 1 for k in range(10, -1, -1)] + [0, 0, 0] + [len(data) >> k & 1 for k in range(3, -1, -1)]
    for b in data: body += [b >> k & 1 for k in range(7, -1, -1)]
    crc = [can_crc15(body) >> k & 1 for k in range(14, -1, -1)]
    if spoil is not None: crc[spoil] ^= 1
    out = []; run = 0; last = None
    for b in body + crc:
        out.append(b); run = run + 1 if b == last else 1; last = b
        if run == 5: out.append(1 - b); last = 1 - b; run = 1
    return out + [1] * 10

class CanSender:
    """Puts bits on the bus, one per bit time, from a given cycle on."""
    def __init__(s, bit=120): s.bit = bit; s.bits = []; s.t0 = 0
    def send(s, bits, at): s.bits = list(bits); s.t0 = at
    def __call__(s, T):
        k = (T - s.t0) // s.bit
        return s.bits[k] if T >= s.t0 and k < len(s.bits) else 1

class CanMonitor:
    """Listens to the bus and takes every frame apart: called once a cycle with the bus level.
    frames: (identifier, data, CRC right, somebody acknowledged, the fixed bits after the CRC all right)."""
    def __init__(s, bit=120): s.bit = bit; s.frames = []; s.errors = []; s.quiet = 0; s.on = False; s.prev = 1
    def __call__(s, T, v):
        B = s.bit
        if not s.on:
            if v: s.quiet += 1
            elif s.quiet >= 7 * B - B // 2: s.on = True; s.t0 = T; s.n = 0; s.raw = []; s.run = 0; s.last = None; s.tail = []; s.need = None
            else: s.quiet = 0
            s.prev = v; return
        if s.prev and not v: s.t0 = T - round((T - s.t0) / B) * B          # every falling edge is the start of a bit
        s.prev = v
        if T != s.t0 + s.n * B + B // 2: return
        s.n += 1
        if s.need is None or len(s.raw) < s.need or (not s.tail and s.run == 5):       # still in the stuffed part
            if s.run == 5:
                if v == s.last: s.errors.append((T, 'six bits alike')); s.on = False; s.quiet = 0; return
                s.run = 1; s.last = v; return
            s.raw.append(v); s.run = s.run + 1 if v == s.last else 1; s.last = v
            if len(s.raw) == 19: s.need = 19 + 8 * min(8, int(''.join(map(str, s.raw[15:19])), 2)) + 15
            return
        s.tail.append(v)
        if len(s.tail) == 10:
            r = s.raw; n = (s.need - 34) // 8; val = lambda bits: int(''.join(map(str, bits)), 2)
            data = [val(r[19 + 8 * i:27 + 8 * i]) for i in range(n)]
            s.frames.append((val(r[1:12]), data, can_crc15(r[:-15]) == val(r[-15:]), s.tail[1] == 0, s.tail[0] == 1 and all(s.tail[2:])))
            s.on = False; s.quiet = 7 * B if all(s.tail[2:]) else 0           # the end of frame was seven bits of silence already


class SwdTarget:
    """An SW-DP as far as the wire goes: line reset, requests with their parity, ACK, turnarounds, 32 data bits
    with parity.  Register 0 reads as the ID; registers 1 and 2 can be written and read back; anything addressed
    to an access port is answered WAIT.  Called once a cycle with the clock and the data line as they are on the
    pins; returns what it drives on the data line: 0, 1, or None."""
    ID = 0x2BA01477
    def __init__(s): s.prev = 0; s.ones = 0; s.zeros = 0; s.state = 'dead'; s.drive = None; s.reg = [0, 0, 0, 0]; s.n = 0; s.sh = 0; s.log = []
    def __call__(s, T, clk, dio):
        rise = clk and not s.prev; s.prev = clk
        if not rise: return s.drive
        if s.drive is None:                                    # the host has the line
            s.ones = s.ones + 1 if dio else 0; s.zeros = 0 if dio else s.zeros + 1
            if s.ones >= 50: s.state = 'reset'; s.n = 0
        st = s.state
        if st == 'reset':
            if s.zeros >= 2: s.state = 'idle'
        elif st == 'idle':
            if dio: s.state = 'req'; s.sh = 1; s.n = 1
        elif st == 'req':
            s.sh |= dio << s.n; s.n += 1
            if s.n == 8:
                r = s.sh; ok = (r >> 1 ^ r >> 2 ^ r >> 3 ^ r >> 4 ^ r >> 5) & 1 == 0 and not r >> 6 & 1 and r >> 7 & 1
                s.req = r; s.state = 'turn' if ok else 'idle'; s.log.append(('request', r, bool(ok)))
        elif st == 'turn':                                     # the edge in the turnaround: the first ACK bit goes out
            ap, rnw, a = s.req >> 1 & 1, s.req >> 2 & 1, s.req >> 3 & 3
            s.ack = 2 if ap else 1; s.rnw = rnw; s.a = a; s.n = 0; s.state = 'ack'; s.drive = s.ack & 1
        elif st == 'ack':
            s.n += 1
            if s.n < 3: s.drive = s.ack >> s.n & 1
            elif s.ack != 1: s.drive = None; s.state = 'idle'
            elif s.rnw:
                s.val = s.ID if s.a == 0 else s.reg[s.a]; s.n = 0; s.state = 'rdata'; s.drive = s.val & 1
            else: s.drive = None; s.n = 0; s.sh = 0; s.state = 'wturn'
        elif st == 'rdata':
            s.n += 1
            if s.n < 32: s.drive = s.val >> s.n & 1
            elif s.n == 32: s.drive = bin(s.val).count('1') & 1
            else: s.drive = None; s.state = 'idle'; s.log.append(('read', s.a, s.val))
        elif st == 'wturn': s.state = 'wdata'
        elif st == 'wdata':
            if s.n < 32: s.sh |= dio << s.n; s.n += 1
            else:
                good = bin(s.sh).count('1') & 1 == dio; s.log.append(('write', s.a, s.sh, good)); s.state = 'idle'
                if good and s.a in (1, 2): s.reg[s.a] = s.sh
        return s.drive
