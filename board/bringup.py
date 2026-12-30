# SPDX-License-Identifier: Apache-2.0
"""First power-on of a Moirai, one step at a time, each step leaning only on the ones before it.

    1 ident    the host port answers
    2 memory   the data memory keeps what is written
    3 echo     program memory, a thread, a FIFO and the trace memory: no pin involved
    4 pins     every pin, both ways
    5 clock    a 1 kHz square wave, measured: the clock is what it should be and time is kept
    6 flash    the chip is an SPI flash memory, and the board reads it
    7 eeprom   the chip is an I2C EEPROM, and the board finds, writes and reads it
    8 display  one segment going round the board's display, to look at

run(m, io) takes the chip (board/moirai.py) and the board around it.  On the demo board that is
board/board.py; in the tests it is the simulated chip with models on its pins (test/test.py,
bring_up).  The steps are the same lines in both.

io has to offer:
    uo()                    the chip's eight outputs, as a number
    ui(v)                   drive the chip's inputs 8-12 (ui[4:0])
    uio(v)                  drive pads 0-7 with v, or let go of all of them (None)
    pulse(k, level)         seconds that output k next spends at level, a whole pulse
    spi(sck, mosi, miso, cs)    an SPI controller on four pads:  .xfer(tx, n) -> n bytes, .close()
    i2c(scl, sda)               an I2C controller on two pads:   .scan(), .write(dev, addr, data),
                                                                 .read(dev, addr, n), .close()
"""
from moirai import LATE, NO_THREAD, TRACE_FULL, RUNNING
from images import IMAGES

LAT = 10
BAD = LATE | NO_THREAD | TRACE_FULL


class Fail(Exception):
    pass


def want(what, got, expected):
    if got != expected:
        raise Fail('%s: %r, expected %r' % (what, got, expected))


def healthy(m, running=True):
    """No instruction ran late, no thread was refused, nothing was lost."""
    f = m.flags()
    if f & BAD: raise Fail('flags %02x' % f)
    if running and not f & RUNNING: raise Fail('no thread is running')


def ident(m, io):
    v = m.ident()
    if v != 0x4E:
        raise Fail('the ID reads %02x, not 4e.  Is the project selected, clocked and out of reset?' % v)
    m.reset(); m.latency(LAT); m.open_drain(0); m.trace_setup()
    want('flags after a reset', m.flags(), 0)
    want('threads alive after a reset', m.active(), 0)
    want('room in the four FIFOs', [m.free(c) for c in range(4)], [16, 16, 16, 16])
    return 'ID 4e, nothing running, four empty FIFOs'


def memory(m, io):
    pat = [(0x9E3779B1 * (i + 1)) & 0xffffffff for i in range(16)] + [0, 0xffffffff, 0xaaaaaaaa, 0x55555555]
    m.mem_write(0x1EC, pat)                             # the last twenty words
    m.mem_write(0, pat[::-1])                           # and the first
    want('the last words', m.mem_read(0x1EC, 20), pat)
    want('the first words', m.mem_read(0, 20), pat[::-1])
    return '40 words written and read back'


def echo(m, io):
    m.reset(); L = m.load_image(IMAGES['echo']); m.go(L['echo'])
    data = bytes(range(0xF0, 0x100)) + bytes(range(24))     # forty bytes: more than a FIFO holds at once
    m.send(0, data)
    want('bytes back', m.recv(0, len(data)), [(b + 1) & 255 for b in data])
    want('threads alive', m.active(), 1)
    healthy(m)
    return '40 bytes through a thread and back'


def pins(m, io):
    m.reset(); L = m.load_image(IMAGES['pins']); m.go(L['pins'])
    io.uio(None)
    for out, pads, ins, ext in ((0x15, 0x5A, 0x0A, 0xC3), (0x2A, 0xA5, 0x15, 0x3C), (0x3F, 0x00, 0x1F, 0xFF), (0x00, 0xFF, 0x00, 0x00)):
        io.ui(ins)
        m.send(0, [out, pads])
        back, seen = m.recv(0, 2)
        want('outputs 8-13', io.uo() & 0x3F, out)
        want('pads 0-7, driven by the chip and read by the chip', back, pads)
        want('inputs 8-12', seen & 0x1F, ins)
        io.uio(ext)                                     # the chip has let go: now the board drives
        m.send(0, [0])
        want('pads 0-7, driven by the board', m.recv(0, 1)[0], ext)
        io.uio(None)
    healthy(m)
    return '6 outputs, 5 inputs and 8 pads, each seen high and low, the pads in both directions'


def clock(m, io):
    m.reset(); L = m.load_image(IMAGES['wave']); m.go(L['wave'])
    hi = io.pulse(0, 1); lo = io.pulse(0, 0)
    for name, t in (('high', hi), ('low', lo)):
        if not 0.000490 <= t <= 0.000510:
            raise Fail('%s for %.1f us, not 500: a clock of %.2f MHz?' % (name, t * 1e6, 60.0 * 0.0005 / t))
    healthy(m)
    return '%.1f us high, %.1f us low: 1 kHz from a 60 MHz clock; never more than %d cycles behind' % (hi * 1e6, lo * 1e6, m.lag())


def flash(m, io):
    rom = bytes((i * 167 + (i >> 8) * 59 + 13) & 255 for i in range(1024))
    m.reset(); m.latency(8); m.trace_setup(split=256)       # the ring keeps to the upper half; the lower is the part's contents
    L = m.load_image(IMAGES['flash'])
    m.mem_write(0, [rom[4 * i] << 8 | rom[4 * i + 1] | rom[4 * i + 2] << 24 | rom[4 * i + 3] << 16 for i in range(256)])
    bus = io.spi(0, 1, 2, 3)
    try:
        m.go(L['flash'])
        want('RDID', bytes(bus.xfer(b'\x9f', 3)), b'\xc2\x20\x15')
        want('RDSR', bytes(bus.xfer(b'\x05', 1)), b'\x00')
        for a, n in ((0, 16), (0x101, 7), (0x3f0, 16)):
            want('READ %d bytes at %03x' % (n, a), bytes(bus.xfer(bytes([3, 0, a >> 8, a & 255]), n)), rom[a:a + n])
        m.mem_write(8, [0xdead | 0xbeef << 16])             # the board changes four bytes from the side
        want('READ after the change', bytes(bus.xfer(b'\x03\x00\x00\x20', 4)), b'\xde\xad\xbe\xef')
    finally:
        bus.close()
    healthy(m)
    m.latency(LAT); m.trace_setup()
    return 'identified as C2 20 15, 39 bytes read at three addresses, 4 more after a change from the side'


def eeprom(m, io):
    m.reset(); m.latency(14); m.open_drain(0x03)
    L = m.load_image(IMAGES['eeprom'])
    m.mem_write(0, [0] * 128)                               # 256 bytes, one to a half word
    m.mem_write(8, [0x00BB00AA, 0x00DD00CC])                # bytes 16-19, put there by the board
    bus = io.i2c(0, 1)
    try:
        m.go(L['ee'])
        want('devices on the bus', list(bus.scan()), [0x50])
        bus.write(0x50, 0x40, b'\xde\xad\xbe\xef')
        want('read back', bytes(bus.read(0x50, 0x40, 4)), b'\xde\xad\xbe\xef')
        want('the bytes put there from the side', bytes(bus.read(0x50, 0x10, 4)), b'\xaa\xbb\xcc\xdd')
    finally:
        bus.close()
    w = m.mem_read(0x20, 2)
    want('in the data memory', [w[0] & 255, w[0] >> 16 & 255, w[1] & 255, w[1] >> 16 & 255], [0xDE, 0xAD, 0xBE, 0xEF])
    healthy(m)
    m.open_drain(0); m.latency(LAT)
    return 'found at 50, 4 bytes written and read, 4 more that the board put in its memory'


def display(m, io):
    m.reset(); L = m.load_image(IMAGES['chase']); m.go(L['chase'])
    lit = io.uo() & 0x3F
    if lit not in (1, 2, 4, 8, 16, 32): raise Fail('outputs 8-13 read %02x, not one of six' % lit)
    healthy(m)
    return 'one segment is going round the display, fifteen steps a second'


STEPS = (ident, memory, echo, pins, clock, flash, eeprom, display)


def run(m, io, say=print, steps=STEPS):
    """Run the steps in order.  Returns [(name, passed, what was found)]; a step that fails does not stop the rest."""
    out = []
    for step in steps:
        try:
            text = step(m, io); ok = True
        except Exception as e:
            text = '%s: %s' % (type(e).__name__, e); ok = False
        out.append((step.__name__, ok, text))
        say('%-8s %s  %s' % (step.__name__, 'ok  ' if ok else 'FAIL', text))
    say('%d of %d steps passed' % (len([x for x in out if x[1]]), len(out)))
    return out
