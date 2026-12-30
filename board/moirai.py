# SPDX-License-Identifier: Apache-2.0
"""Moirai's host port from Python.

This one file runs under MicroPython on the demo board's RP2 and under Python on a PC.  It needs
one thing from outside: a function that does one SPI transfer, chip select low from the first byte
to the last, and returns what came back.

    m = Moirai(xfer)            # xfer(bytes) -> the bytes read, same length
    m.reset()                   # stop everything, clear the flags, empty the trace
    m.latency(10)
    labels = m.load(words)      # or m.load_image(IMAGES['uart'])
    m.go(labels['uart'])
    m.send(0, b'hello')         # bytes for the program to pop from channel 0
    m.recv(0, 5)                # bytes the program pushed on channel 0

The port is SPI mode 0, most significant bit first.  Write at clk/8 or slower and read at clk/10
or slower: at 60 MHz that is 6 MHz, far above what an interpreter reaches by moving pins.

The chip never drops anything the host sends in silence: it raises "write lost", and a memory word
read before it had arrived raises "word not ready".  This driver checks both and raises HostError.
"""

ID = 0x4E
# flags (read 01)
LATE, NO_THREAD, TRACE_FULL, RUNNING = 0x80, 0x40, 0x20, 0x10
# trace state (fifth byte of read 06)
WRITE_LOST, NOT_READY, FROZEN, TRIGGERED, EDGE_LOST, FULL = 0x20, 0x10, 0x08, 0x04, 0x02, 0x01


class HostError(Exception):
    pass


def _be(words):
    out = bytearray()
    for w in words:
        out.append(w >> 24 & 255); out.append(w >> 16 & 255); out.append(w >> 8 & 255); out.append(w & 255)
    return out


class Moirai:
    def __init__(self, xfer):
        self.x = xfer
        self.split = 0                      # first word of the trace ring (words below it are the program's own)
        self.haddr = None                   # where the chip's memory address is, when that is known
        self.reread = 0                     # memory reads done again because a word had not arrived
        self._fresh()

    def _fresh(self):
        self.q = [[], [], [], []]           # bytes pushed on each channel
        self.qw = [[], [], [], []]          # 16-bit words pushed on each channel
        self.records = []                   # every trace record: (time or None, kind, 16 bits)
        self.epoch = None
        self.haddr = None

    # ---- the two transfers everything else is made of
    def wr(self, a, data=()):
        buf = bytearray(1 + len(data)); buf[0] = 0x80 | a; buf[1:] = bytes(data)
        self.x(buf)

    def rd(self, a, n=1):
        buf = bytearray(1 + n); buf[0] = a
        return bytes(self.x(buf))[1:]

    # ---- state
    def ident(self):
        """0x4E from a Moirai that is selected, clocked and out of reset."""
        return self.rd(0)[0]

    def flags(self):
        """{late, no free thread, trace full, any thread running, sig[3:0]}"""
        return self.rd(1)[0]

    def active(self):
        """One bit per thread that is alive."""
        return self.rd(2)[0] | self.rd(3)[0] << 8

    def lag(self):
        """The most cycles an instruction has run behind its own time since the flags were cleared."""
        return self.rd(7)[0]

    def free(self, ch):
        """Room in the FIFO that feeds channel ch, in bytes."""
        return self.rd(0x1C + ch)[0]

    def check(self):
        """Raise if the chip had to drop something this host sent."""
        st = self.trace_state()[2]
        if st & WRITE_LOST:
            raise HostError('write lost: the chip could not keep something the host sent')
        return st

    # ---- control
    def reset(self):
        """Stop every thread, clear the flags and empty the trace and the FIFOs."""
        self.wr(0, [0x13]); self._fresh()

    def clear(self):
        """Clear the flags (and the largest lag)."""
        self.wr(0, [0x02])

    def latency(self, n):
        """Cycles between a thread's write and the pad, 1 to 16.  A pin is seen n + 4 cycles after it is written."""
        if not 1 <= n <= 16: raise ValueError('latency is 1 to 16')
        self.wr(1, [n])

    def open_drain(self, mask):
        """Pads 0-7 whose 1 means "let go"."""
        self.wr(2, [mask & 255])

    def load(self, words, at=0):
        """Write program words from address at on."""
        if at + len(words) > 512: raise ValueError('the program memory has 512 words')
        self.wr(8, bytes([at >> 8, at & 255]) + _be(words))
        self.check()

    def load_image(self, image, at=0):
        """Load an image made by tools/mkimage.py: (labels, words).  Returns the labels."""
        labels, words = image
        if at: raise ValueError('an image is assembled for one place: make it again with another origin')
        self.load(words)
        return labels

    def go(self, pc, frame=0):
        """Start a thread at pc, in frame 0 to 3."""
        self.wr(4, [frame << 1 | pc >> 8, pc & 255])
        self.check()

    def send(self, ch, data, tries=1000):
        """Bytes for the program to pop from channel ch.  Waits for room: the FIFO holds 16."""
        data = bytes(data); i = 0
        while i < len(data):
            n = self.free(ch)
            if n:
                self.wr(0x10 + ch, data[i:i + n]); i += n
            else:
                tries -= 1
                if tries < 0: raise HostError('channel %d: the program does not take its bytes' % ch)
        self.check()

    # ---- data memory, 512 words of 32 bits, shared with the trace
    def mem_write(self, addr, words):
        self.wr(0x0A, [addr >> 8, addr & 255]); self.haddr = None
        self.wr(9, _be(words))
        self.check()

    def mem_read(self, addr, n):
        self.haddr = None
        return self._words(addr, n)

    def _words(self, addr, n):
        # The memory serves the trace and the threads before the host, and the port cannot make its
        # reader wait.  A word that had not arrived raises "word not ready"; setting the address again
        # clears that, and the words are read again.
        for attempt in range(8):
            if self.haddr != addr: self.wr(0x0A, [addr >> 8, addr & 255])
            b = self.rd(9, 4 * n); self.haddr = None
            st = self.check()
            if not st & NOT_READY:
                return [b[4 * i] << 24 | b[4 * i + 1] << 16 | b[4 * i + 2] << 8 | b[4 * i + 3] for i in range(n)]
            self.reread += 1
        raise HostError('%d memory words at %d: not ready in 8 attempts' % (n, addr))

    # ---- the trace: what programs push, and what the chip records about its pins
    def trace_setup(self, pins=0, drive=0, wrap=False, fifo=False, mark=False, split=0, post=0):
        """Choose what the trace memory records, and empty it.
        pins: pins whose edges are recorded.  drive: pins whose direction changes are recorded.
        wrap: keep the newest records when full.  fifo: stop a pushing thread instead of losing a record.
        split: the ring starts at this word; the words below are the program's.  post: records kept after a freeze."""
        self.split = split
        self.wr(5, [pins >> 8, pins & 255, drive >> 8, drive & 255, int(wrap) | int(fifo) << 1 | int(mark) << 2,
                    split >> 8, split & 255, post >> 8, post & 255])
        self.wr(0, [0x10]); self._fresh()

    def trace_state(self):
        """(write pointer, read pointer, {write lost, word not ready, frozen, triggered, edge lost, full})"""
        b = self.rd(6, 5)
        return b[0] << 8 | b[1], b[2] << 8 | b[3], b[4]

    def poll(self):
        """Take the new records out of the trace memory and sort them.  Returns how many there were."""
        wp, rp, st = self.trace_state(); size = 512 - self.split
        n = (wp - rp) % size
        if not n: return 0
        ws = self._words(rp, n); self.haddr = wp            # the chip's address wraps with the ring, and now rests at wp
        self.wr(6, [wp >> 8, wp & 255])                     # these are read: the chip may use the room again
        for w in ws:
            kind = w >> 28
            if kind == 2:
                self.epoch = w & 0x0fffffff; continue
            t = None if self.epoch is None else self.epoch << 12 | (w >> 16 & 0xfff)
            self.records.append((t, kind, w & 0xffff))
            if 4 <= kind < 8: self.q[kind - 4].append(w & 255)
            elif 8 <= kind < 12: self.qw[kind - 8].append(w & 0xffff)
        return n

    def recv(self, ch, n, words=False, tries=2000):
        """n bytes (or 16-bit words) the program pushed on channel ch.  Gives up after tries empty polls."""
        q = self.qw[ch] if words else self.q[ch]
        while len(q) < n:
            if not self.poll():
                tries -= 1
                if tries < 0:
                    raise HostError('channel %d: %d of %d arrived; flags %02x' % (ch, len(q), n, self.flags()))
        out = q[:n]; del q[:n]
        return out
