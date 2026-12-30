# SPDX-License-Identifier: Apache-2.0
"""Host driver and pin helpers for the cocotb tests. Everything goes through the chip's pins."""
import os, sys
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ClockCycles
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../tools'))
from moasm import Asm
FW = os.path.join(os.path.dirname(__file__), '../fw')

def bits(sig):
    """Value of a signal; an undefined bit reads as 0.  MISO is undefined after the last word
    of a memory read, when the port has already fetched the next, not yet written, word."""
    return int(str(sig.value).replace('x', '0').replace('X', '0').replace('z', '0').replace('Z', '0'), 2)

# The tests drive the pins and read them on the clock's falling edge.  At zero delay it does not matter where in
# the cycle that edge is.  With the layout's delays it does: MOIRAI_CLK_HIGH (picoseconds) puts it that long after
# the rising edge, where the outputs have settled (the timing analysis requires them 13.3 ns after the edge) and
# the inputs still have the rest of the cycle.
HIGH = int(os.environ['MOIRAI_CLK_HIGH']) if os.environ.get('MOIRAI_CLK_HIGH') else None

class Chip:
    """ui[7]=CSn ui[6]=MOSI ui[5]=SCK uo[7]=MISO.  Protocol pins: uio[7:0], ui[4:0] = pins 8-12, uo[5:0] = pins 8-13."""
    ck = None                                    # the one clock of a run with MOIRAI_CLK_HIGH
    def __init__(s, dut):
        s.d = dut; s.ui = 0x80 | 0x1f; s.ext = 0xff; s.exten = 0x00; s.busy = False; s.hooks = []
        s.tape = None                            # a list here records every cycle: bit k is pin k (0-7 the pads, 8-13 the outputs)
        s.q = [[] for _ in range(4)]; s.qw = [[] for _ in range(4)]; s.qt = [[] for _ in range(4)]; s.trace = []; s.ep = None; s.split = 0; s.haddr = None
        s.reread = 0                             # memory reads done again because a word had not arrived
        s.lossy = False                          # True in a test that makes the host port drop things on purpose
        s.low = [0, 0, 0]; s.high = [0, 0, 0]   # broken board, planted by a test: pads, outputs as the board sees them, inputs 8-12 stuck low / high
    async def start(s, lat=10, od=0):
        d = s.d; d.ena.value = 1; d.ui_in.value = s.ui; d.uio_in.value = 0xff; d.rst_n.value = 0
        import cocotb
        if HIGH is None: cocotb.start_soon(Clock(d.clk, 16666, 'ps').start())
        elif Chip.ck is None or Chip.ck.done(): Chip.ck = Clock(d.clk, 16666, 'ps', period_high=HIGH).start()
        await ClockCycles(d.clk, 5); await FallingEdge(d.clk); d.rst_n.value = 1; await ClockCycles(d.clk, 3)
        cocotb.start_soon(s._pads())
        await s.wr(1, [lat]); await s.wr(2, [od]); s.lat = lat
    async def _pads(s):
        """Every pad has a pull-up. A chip-driven or externally driven 0 wins (wired-AND)."""
        d = s.d; s.cyc = 0
        while True:
            await FallingEdge(d.clk)
            o, oe = int(d.uio_out.value), int(d.uio_oe.value)
            s.chip = (o | ~oe) & 0xff; s.chipoe = oe & 0xff
            s.uo = (bits(d.uo_out) | s.high[1]) & ~s.low[1]
            if os.environ.get('LATE') and int(d.user_project.sys.core.ev_late.value): print('LATE at', s.cyc, ' '.join(f'{a}:{b[2:]}@{l}/{cy % 1000}' for cy, a, b, l in s.trail[-(int(os.environ['LATE']) if os.environ['LATE'].isdigit() else 8):]))
            if os.environ.get('LAGS'):                       # LAGS=1 make: how far behind does each test let the chip fall?
                k = d.user_project.sys.core
                if int(k.xv.value) and int(k.lag.value) > getattr(s, 'worst', 2):
                    s.worst = int(k.lag.value); print(f'LAG {s.worst} of {s.lat} at cycle {s.cyc}, thread {int(k.xth.value)}, word {int(k.xpc.value)}')
            if os.environ.get('MARGIN'):                     # MARGIN=1 make: the largest lag of each kind of instruction, and where
                k = d.user_project.sys.core
                if int(k.xv.value):
                    ir = int(k.ir.value); lg = int(k.lag.value); o = ir >> 28; am = 0 if o == 5 else ir >> 25 & 7; cn = ir >> 14 & 15
                    kinds = ['any']
                    if o in (1, 11, 13) or (o == 14 and not ir >> 5 & 1) or (o == 0 and ((ir >> 5 & 3) != 3 or (ir >> 12 & 3) != 3)): kinds.append('pin write (limit: latency - 1)')
                    if o in (2, 12) or (o == 14 and ir >> 5 & 1) or (o == 3 and cn in (5, 6)): kinds.append('pin read (limit 15)')
                    if 2 <= am <= 6: kinds.append('wait (limit 15 or 16)')
                    if am == 1 and ir >> 24 & 1: kinds.append('sync delay (limit 16 - bit time)')
                    m = s.__dict__.setdefault('margin', {}); tr = s.__dict__.setdefault('mtrail', [])
                    tr.append((int(k.xth.value), int(k.xpc.value), lg)); del tr[:-16]
                    for x in kinds:
                        if lg > m.get(x, (-1,))[0]: m[x] = (lg, int(k.xth.value), int(k.xpc.value), s.cyc, list(tr))
            if os.environ.get('LATE'):
                k = d.user_project.sys.core; s.trail = getattr(s, 'trail', [])[-60:]
                if int(k.xv.value): s.trail.append((s.cyc, int(k.xth.value), hex(int(k.xpc.value)), int(k.lag.value)))
            for h in s.hooks: h()
            s.bus = (s.chip & (s.ext | ~s.exten) | s.high[0]) & ~s.low[0] & 0xff
            if s.tape is not None: s.tape.append(s.bus | s.uo << 8)
            d.uio_in.value = s.bus; d.ui_in.value = (s.ui | s.high[2]) & ~s.low[2]; s.cyc += 1
    def decode(s, pins, stack, show, rate=60e6, skip=0, tape=None):
        """What sigrok's decoders (tools/sigrok.py) make of the recorded pins; None if sigrok-cli is not installed.
        SIGROK_SHOW=n prints the first n annotations."""
        import sigrok
        tape = s.tape if tape is None else tape
        out = sigrok.decode([[x >> k & 1 for x in tape[skip:]] for k in pins], stack, show, rate)
        if os.environ.get('SIGROK_SHOW') and out is not None: print('SIGROK', stack, len(out), out[:int(os.environ['SIGROK_SHOW'])])
        return out
    def set_ui(s, k, v): s.ui = s.ui & ~(1 << k) | (v << k)
    def drive(s, k, v):
        """v = 0, 1 or None (release)"""
        if v is None: s.exten &= ~(1 << k)
        else: s.exten |= 1 << k; s.ext = s.ext & ~(1 << k) | v << k
    def pin(s, k): return s.bus >> k & 1
    async def clk(s, n=1):
        for _ in range(n): await FallingEdge(s.d.clk)
    async def xfer(s, data, half=5):
        while s.busy: await s.clk()
        s.busy = True; s.set_ui(7, 0); await s.clk(half); r = []
        for b in data:
            x = 0
            for i in range(7, -1, -1):
                s.set_ui(6, b >> i & 1); await s.clk(half)
                x = x << 1 | (bits(s.d.uo_out) >> 7 & 1); s.set_ui(5, 1); await s.clk(half); s.set_ui(5, 0)
            r.append(x)
        await s.clk(half); s.set_ui(7, 1); await s.clk(half); s.busy = False
        return r
    async def wr(s, a, data): await s.xfer([0x80 | a] + list(data))
    async def rd(s, a, n=1): return (await s.xfer([a] + [0] * n))[1:]
    async def load(s, name, at=0, **defs):
        with open(f'{FW}/{name}.s') as f: p = Asm(f.read(), origin=at, defs=defs)
        await s.wr(8, [at >> 8, at & 255] + [b for w in p.words for b in w.to_bytes(4, 'big')])
        return p.labels
    async def load_text(s, text, at=0, **defs):
        """Assemble a program given as text and load it."""
        p = Asm(text, origin=at, defs=defs)
        await s.wr(8, [at >> 8, at & 255] + [b for w in p.words for b in w.to_bytes(4, 'big')])
        return p.labels
    async def load_sv(s, name, at=0, **params):
        """Compile sv/NAME.sv with tools/mosv.py and load it.  It starts at its first word."""
        import mosv
        with open(f'{FW}/../sv/{name}.sv') as f: asm, m = mosv.compile_sv(f.read(), params)
        p = Asm(asm, origin=at)
        if m['od_mask']: await s.wr(2, [m['od_mask']])                     # pins the source marks open_drain
        await s.wr(8, [at >> 8, at & 255] + [b for w in p.words for b in w.to_bytes(4, 'big')])
        return p.labels
    async def go(s, pc, frame=0): await s.wr(4, [frame << 1 | pc >> 8, pc & 255])
    async def send(s, ch, data): await s.wr(0x10 + ch, data)
    async def kill(s):
        """Stop every thread, clear the flags and empty the trace."""
        await s.wr(0, [0x13]); s.q = [[] for _ in range(4)]; s.qw = [[] for _ in range(4)]; s.qt = [[] for _ in range(4)]; s.trace = []; s.ep = None; s.haddr = None
    async def trace_setup(s, pins=0, drive=0, wrap=False, fifo=False, mark=False, split=0, post=0):
        """Choose what the trace memory records, and empty it."""
        s.split = split
        await s.wr(5, [pins >> 8, pins & 255, drive >> 8, drive & 255, wrap | fifo << 1 | mark << 2,
                       split >> 8, split & 255, post >> 8, post & 255])
        await s.wr(0, [0x10]); s.trace = []; s.ep = None; s.haddr = None
    async def trace_state(s):
        """(write pointer, read pointer, {write lost, word not ready, frozen, triggered, edge lost, full})"""
        b = await s.rd(6, 5); return b[0] << 8 | b[1], b[2] << 8 | b[3], b[4]
    async def mem_words(s, addr, n):
        """n memory words from addr.  The memory port serves the trace and the threads before the host, and
        the host port cannot make its reader wait: a word that had not arrived when its turn came raises
        'word not ready' (bit 4 of the trace state).  Then the address is set again, which clears it, and
        the words are read again."""
        for attempt in range(8):
            if s.haddr != addr: await s.wr(0x0A, [addr >> 8, addr & 255])
            b = await s.rd(9, 4 * n); s.haddr = None
            st = (await s.trace_state())[2]
            assert s.lossy or not st & 0x20, 'the host port had to drop something this test sent'
            if not st & 0x10:
                return [int.from_bytes(bytes(b[4*i:4*i+4]), 'big') for i in range(n)]
            s.reread += 1
        raise AssertionError(f'{n} memory words at {addr}: not ready in 8 attempts')
    async def mem_read(s, addr, n):
        s.haddr = None
        return await s.mem_words(addr, n)
    async def mem_write(s, addr, words):
        await s.wr(0x0A, [addr >> 8, addr & 255]); s.haddr = None
        await s.wr(9, [x for w in words for x in w.to_bytes(4, 'big')])
    async def poll(s, ack=True):
        """Read new records from the trace memory and sort them into the channel queues."""
        wp, rp, st = await s.trace_state(); size = 512 - s.split
        n = (wp - rp) % size
        if not n: return 0
        ws = await s.mem_words(rp, n); s.haddr = wp
        if ack: await s.wr(6, [wp >> 8, wp & 255])
        for w in ws:
            kind = w >> 28
            if kind == 2: s.ep = w & 0x0fffffff; continue
            t = None if s.ep is None else s.ep << 12 | (w >> 16 & 0xfff)
            s.trace.append((t, kind, w & 0xffff))
            if 4 <= kind < 8: s.q[kind - 4].append(w & 255); s.qt[kind - 4].append(t)
            elif 8 <= kind < 12: s.qw[kind - 8].append(w & 0xffff)
        return n
    async def recv(s, ch, n, timeout=200000, words=False):
        q = s.qw[ch] if words else s.q[ch]; t0 = s.cyc
        while len(q) < n:
            if not await s.poll() and s.cyc - t0 > timeout:
                raise AssertionError(f'channel {ch}: got {q} waiting for {n}; flags {(await s.rd(1))[0]:02x}')
        out = q[:n]; del q[:n]
        return out
    async def flags(s): return (await s.rd(1))[0]
    async def lag(s):
        """The largest number of cycles an instruction has run behind its own time since the flags were cleared."""
        return (await s.rd(7))[0]
