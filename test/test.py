# SPDX-License-Identifier: Apache-2.0
"""Protocol tests at the chip's pins. The far end of every link is a separate
Python model written from the protocol's rules, not from the firmware."""
import os, random, zlib, cocotb
from host import Chip
LATE, SPINFAIL, OVF = 0x80, 0x40, 0x20

async def uart_send(c, pin, data, bit):
    for b in data:
        for v in [0] + [b >> i & 1 for i in range(8)] + [1]:
            c.set_ui(pin, v); await c.clk(bit)
async def uart_recv(c, get, n, bit):
    out = []
    while len(out) < n:
        while get(): await c.clk()
        await c.clk(bit // 2); assert get() == 0; v = 0
        for i in range(8): await c.clk(bit); v |= get() << i
        await c.clk(bit); assert get() == 1, 'framing'; out.append(v)
    return out

@cocotb.test()
async def host_port(dut):
    c = Chip(dut); await c.start()
    assert (await c.rd(0))[0] == 0x4E
    assert await c.flags() == 0
    depth = (await c.rd(0x1c))[0]; assert depth in (8, 16)        # 16 unless built with MOIRAI_FIFO_AW=3
    await c.send(2, [1, 2, 3]); assert (await c.rd(0x1e)) == [depth - 3]

@cocotb.test()
async def host_port_says_what_it_dropped(dut):
    """The host port cannot make its sender wait.  A byte for a full FIFO, a thread start on top of one that is
    still waiting for a free thread, a word on top of one the memory has not taken yet: each raises 'write lost'."""
    c = Chip(dut); await c.start(); c.lossy = True
    lost = lambda st: st >> 5 & 1
    async def state(): return (await c.trace_state())[2]
    depth = (await c.rd(0x1f))[0]
    await c.send(3, list(range(depth))); assert (await c.rd(0x1f)) == [0] and not lost(await state())
    assert c.uo >> 6 & 1 == 0
    await c.send(3, [0xEE]); assert lost(await state()), 'a byte for a full FIFO'
    assert c.uo >> 6 & 1 == 1, 'and the pin that asks for attention is up'
    await c.wr(0, [2]); assert not lost(await state()), 'clear flags'
    assert c.uo >> 6 & 1 == 0
    # every thread busy: one start waits, a second one on top of it is lost
    L = await c.load_text('w: nop @neg 12\n jmp w\nx: nop #1\n jmp x #1')
    n = 0
    while True:
        await c.go(L['w']); await c.clk(8); k = bin((await c.rd(2))[0] | (await c.rd(3))[0] << 8).count('1')
        if k == n: break
        n = k
    assert n in range(9, 17) and not lost(await state()), f'{n} threads, and one start waiting'
    await c.go(L['w']); assert lost(await state()), 'a start on top of a start'
    await c.kill(); await c.clk(8); assert await c.rd(2) == [0] and await c.rd(3) == [0], 'kill drops the waiting start too'
    assert not lost(await state())
    # a thread that fetches in every cycle leaves no cycle for a program word
    await c.go(L['x']); await c.clk(20)
    await c.wr(8, [0, 100] + [1, 2, 3, 4]); assert not lost(await state()), 'one word waits'
    await c.wr(8, [0, 101] + [5, 6, 7, 8]); assert lost(await state()), 'the next one cannot'
    await c.kill(); assert not lost(await state()) and await c.flags() == 0

@cocotb.test()
async def uart_full_duplex(dut):
    c = Chip(dut); await c.start(); L = await c.load('uart', BIT=26)       # 2.3 Mbaud
    await c.go(L['uart']); await c.clk(100)
    a, b = b'Clotho spins', b'Atropos cuts'
    t = cocotb.start_soon(uart_recv(c, lambda: c.uo & 1, len(a), 26)); await c.send(0, a)
    await uart_send(c, 0, b, 26)
    assert bytes(await t) == a
    assert bytes(await c.recv(0, len(b))) == b; assert await c.flags() == 0x10

@cocotb.test()
async def uart_fast(dut):
    """fw/uart.s far above 115200 baud.  Both directions at once at 6 Mbaud (ten cycles to the bit) and at 8.57 Mbaud
    (seven): eight bytes wait in the FIFO when the program starts and go out back to back, while a sender whose clock
    is up to 1.6 % off, at every phase against the chip's, sends forty bytes with one stop bit between them.  Then
    one direction at a time at 12 Mbaud, five cycles to the bit: with both at once the two threads would need more
    cycles than there are, and the late flag says so."""
    R = random.Random(13); c = Chip(dut); await c.start(lat=16); note = []
    async def sender(data, period, phase):
        x = c.cyc + 1 + phase; lv = [v for b in data for v in [0] + [b >> i & 1 for i in range(8)] + [1]]
        for k, v in enumerate(lv):
            while c.cyc < x + k * period: await c.clk()
            c.set_ui(0, v)
    for B, both in ((10, True), (7, True), (5, False)):
        await c.kill(); L = await c.load('uart', BIT=B); worst = 0
        for rnd, (period, phase) in enumerate([(B, 0), (B, 0.2), (B, 0.4), (B, 0.6), (B, 0.8), (B * 1.016, 0.3), (B * 0.984, 0.7), (B * 1.016, 0.9), (B * 0.984, 0.1)]):
            a = bytes(R.randrange(256) for _ in range(8)); b = bytes(R.randrange(256) for _ in range(40))
            await c.kill(); c.set_ui(0, 1); await c.clk(40)
            async def listen():
                while not c.uo & 1: await c.clk()                 # (the line is low until a program has driven it)
                return await uart_recv(c, lambda: c.uo & 1, len(a), B)
            await c.send(0, a); t = cocotb.start_soon(listen())
            await c.go(L['uart']); await c.clk(R.randrange(1, 12))
            if not both: assert bytes(await t) == a, (B, rnd)         # at 12 Mbaud: first one way, then the other
            await sender(b, period, phase); await c.clk(100)
            assert bytes(await t) == a, (B, rnd, a)
            assert bytes(await c.recv(0, len(b))) == b, (B, rnd)
            fl = await c.flags(); lag = await c.lag(); worst = max(worst, lag)
            assert fl == 0x10, f'{B} cycles to the bit, round {rnd}: flags {fl:02x}, lag {lag}'
        note.append(f'{60 / B:.2f} Mbaud {"both ways at once" if both else "one way at a time"}: largest lag {worst}')
        if getattr(c, 'margin', None): note.append('(' + ', '.join(f'{k.split(" (")[0]} {v[0]} at word {v[2]:#x}' for k, v in c.margin.items()) + ')'); c.margin = {}
    dut._log.info('UART: ' + '; '.join(note))

@cocotb.test()
async def uart_from_systemverilog(dut):
    """The same test, with the program compiled from sv/uart.sv instead of written in assembly."""
    c = Chip(dut); await c.start(); await c.load_sv('uart', BIT=26)
    await c.go(0); await c.clk(100)
    a, b = b'Lachesis measures', b'from Verilog'
    t = cocotb.start_soon(uart_recv(c, lambda: c.uo & 1, len(a), 26)); await c.send(0, a)
    await uart_send(c, 0, b, 26)
    assert bytes(await t) == a
    assert bytes(await c.recv(0, len(b))) == b; assert await c.flags() == 0x10

@cocotb.test()
async def systemverilog_programs(dut):
    """Four more programs compiled from sv/: the SPI controller, the LED string driver, the pulse-width meter and the baud-rate race."""
    c = Chip(dut); await c.start(lat=15); R = random.Random(5)
    # SPI, mode 0, against a target that shifts on the falling edge and samples on the rising one
    await c.load_sv('spi', HALF=12); await c.go(0); await c.clk(60)
    reply = [R.randrange(256) for _ in range(5)]; tx = [R.randrange(256) for _ in range(5)]
    got = []; st = dict(p=(0, 1), n=0, sh=0); bits = [b >> i & 1 for b in reply for i in range(7, -1, -1)]
    def dev():
        sck, cs, mosi = c.chip & 1, c.chip >> 3 & 1, c.chip >> 1 & 1; p, pcs = st['p']; st['p'] = (sck, cs)
        if cs: c.drive(2, None); return
        if pcs: c.drive(2, bits[0])
        if sck != p:
            if sck:
                st['sh'] = st['sh'] << 1 & 255 | mosi; st['n'] += 1
                if st['n'] % 8 == 0: got.append(st['sh'])
            elif st['n'] < 40: c.drive(2, bits[st['n']])
    c.hooks = [dev]
    await c.send(0, [5] + tx); r = await c.recv(0, 5); await c.clk(80)
    assert got == tx and r == reply, (got, tx, r, reply); c.hooks = []
    assert (await c.flags()) & 0xE0 == 0
    # WS2812: nine bytes for three LEDs, read back from the widths of the high pulses on uo[0]
    await c.kill(); await c.load_sv('ws2812'); await c.go(0); await c.clk(100)
    px = [R.randrange(256) for _ in range(9)]; seen = []; w = dict(hi=0, per=0, was=0)
    def led():
        v = c.uo & 1; w['per'] += 1
        if v: w['hi'] += 1
        if v and not w['was']: seen.append([0, w['per']]); w['hi'] = 1; w['per'] = 0
        if not v and w['was']: seen[-1][0] = w['hi']
        w['was'] = v
    c.hooks = [led]; await c.send(0, px); await c.clk(9 * 8 * 75 + 400); c.hooks = []
    assert len(seen) == 72 and all(h in (24, 48) for h, _ in seen) and all(p == 75 for _, p in seen[1:]), seen[:6]
    assert [sum((seen[8 * i + k][0] == 48) << (7 - k) for k in range(8)) for i in range(9)] == px
    assert (await c.flags()) & 0xE0 == 0
    # pulse widths on ui[0], reported as 16-bit words, while uio[0] blinks
    await c.kill(); c.set_ui(0, 0); await c.load_sv('width'); await c.go(0); await c.clk(40)
    widths = [3, 17, 250, 1, 96]; led = set()
    c.hooks = [lambda: led.add(c.chip & 1)]
    for w in widths: c.set_ui(0, 1); await c.clk(w); c.set_ui(0, 0); await c.clk(31)
    assert await c.recv(0, len(widths), words=True) == widths and led == {0, 1}; c.hooks = []
    assert (await c.flags()) & 0xE0 == 0
    # four receivers race for the line's speed; the winner reports its bit time and carries on receiving
    text = b'Clotho spins, Lachesis measures'; T = [960, 480, 160, 80]
    for k in (2, 3):
        await c.kill(); c.set_ui(0, 1)
        await c.load_sv('autobaud', T9600=T[0], T19200=T[1], T57600=T[2], T115200=T[3]); await c.go(0); await c.clk(300)
        await uart_send(c, 0, text[:12], T[k]); await c.clk(200); await c.poll()
        assert c.qw[1] == [T[k]], (k, c.qw[1]); del c.qw[1][:]
        got = bytes(c.q[0]); del c.q[0][:]
        assert text[:12].endswith(got) and len(got) >= 6, (k, got)
        assert (await c.flags()) & 0xE0 == 0

@cocotb.test()
async def onewire_from_systemverilog(dut):
    """sv/onewire.sv on one open-drain pin, against a device that answers the read-ROM command (tools/devices.py)."""
    import devices
    c = Chip(dut); await c.start(lat=16); c.tape = []; rom = [0x28, 0xff, 0x4b, 0x46, 0x92, 0x16, 0x03, 0x5c]; US = 8
    await c.load_sv('onewire', US=US); await c.go(0); await c.clk(50)
    await c.send(0, [0]); assert await c.recv(0, 1) == [0]                  # nothing on the wire: no presence pulse
    dev = devices.OneWireDevice(rom, us=US)
    def wire():
        d = dev(c.cyc, {'dq': c.chip & (c.ext | ~c.exten) & 1}); c.drive(0, None if d['dq'] else 0)
    c.hooks = [wire]
    await c.send(0, [0]); assert await c.recv(0, 1) == [1]
    await c.send(0, [1, 0x33] + [2] * 8); assert await c.recv(0, 8) == rom and dev.got == [0x33]
    await c.send(0, [0, 1, 0x55, 2]); assert await c.recv(0, 2) == [1, 0xff] and dev.got[:2] == [0x33, 0x55]   # a command it does not know: silence
    assert (await c.flags()) & 0xE0 == 0
    got = c.decode([0], 'onewire_link:owr=0,onewire_network', 'onewire_network', rate=US * 1e6)   # sigrok, told that US cycles are a microsecond
    assert got is None or got == ['Reset/presence: false', 'Reset/presence: true', "ROM command: 0x33 'Read ROM'", 'ROM: 0x5c031692464bff28',
                                  'Reset/presence: true', "ROM command: 0x55 'Match ROM'"], got

@cocotb.test()
async def swd_host(dut):
    """fw/swd.s against a model of a debug port (tools/devices.py): reset, ID, write and read back, WAIT, nobody there."""
    import devices
    c = Chip(dut); await c.start(lat=16); c.tape = []; L = await c.load('swd'); tgt = devices.SwdTarget(); here = [True]
    def wire():
        chip = c.chip >> 1 & 1 if c.chipoe >> 1 & 1 else None
        d = tgt(c.cyc, c.chip & 1, chip if chip is not None else 1) if here[0] else None
        assert d is None or chip is None, 'both ends drive the data line'
        c.drive(1, d)
    c.hooks = [wire]; await c.go(L['swd']); await c.clk(50)
    word = lambda v: [v & 255, v >> 8 & 255, v >> 16 & 255, v >> 24]
    async def read(req):
        await c.send(0, [req]); a = await c.recv(0, 1)
        if a != [1]: return a[0], None, None
        lo, hi = await c.recv(0, 2, words=True); return 1, hi << 16 | lo, (await c.recv(0, 1))[0]
    await c.send(0, [0]); assert await read(0xA5) == (1, tgt.ID, 1)                  # reset, then the ID register
    await c.send(0, [0xA9] + word(0x50000F01)); assert await c.recv(0, 1) == [1]      # write CTRL/STAT
    await c.send(0, [0xB1] + word(0x000000F0)); assert await c.recv(0, 1) == [1]      # write SELECT
    assert await read(0x8D) == (1, 0x50000F01, 1) and await read(0x95) == (1, 0x000000F0, 1)
    assert await read(0x87) == (2, None, None)                                        # an access port: WAIT, and no data phase
    assert await read(0xA5) == (1, tgt.ID, 1)                                         # and the line is in step afterwards
    assert ('write', 1, 0x50000F01, True) in tgt.log and ('write', 2, 0x000000F0, True) in tgt.log
    assert [x[1] for x in tgt.log if x[0] == 'request' and x[2]] == [0xA5, 0xA9, 0xB1, 0x8D, 0x95, 0x87, 0xA5]   # (the switch sequence holds one malformed request)
    here[0] = False; assert await read(0xA5) == (7, None, None)                       # nobody there: the pull-up answers
    assert (await c.flags()) & 0xE0 == 0
    got = c.decode([0, 1], 'swd:swclk=0:swdio=1', 'swd')                                          # sigrok's SWD decoder
    assert got is None or got[:15] == ['LINERESET', 'JTAG->SWD', 'LINERESET', 'IDCODE', 'OK', '0x2ba01477', 'W CTRL/STAT', 'OK', '0x50000f01',
                                       'W SELECT', 'OK', '0x000000f0', 'R CTRL/STAT', 'OK', '0x50000f01'], got

@cocotb.test()
async def can_three_nodes(dut):
    """fw/can.s: two transmitters and a receiver on one chip are three nodes on a CAN bus at 500 kbit/s, with an
    independent sender and monitor (tools/devices.py) as the fourth.  Arbitration, stuffing, CRC, acknowledge."""
    import devices
    c = Chip(dut); await c.start(od=7, lat=16); L = await c.load('can')
    await c.trace_setup(split=16)                # the transmitters keep their frames in the first 16 words of the memory
    mon = devices.CanMonitor(); ext = devices.CanSender()
    wave = [] if os.environ.get('CANWAVE') else None          # CANWAVE=file: every cycle of the bus, for tools/canwave.py
    line = []
    def bus():                                   # three open-drain pins and the outside sender on one wire
        v = int(c.chip & 7 == 7) & ext(c.cyc); mon(c.cyc, v)
        line.append(v)
        if wave is not None: wave.append((c.cyc, c.chip & 7, ext(c.cyc), v))
        for k in range(3): c.drive(k, None if v else 0)
    c.hooks = [bus]
    fr = lambda ident, data: [ident << 5 >> 8, ident << 5 & 255, len(data)] + data
    async def heard(n):                          # what the receiving node told the host about n frames
        await c.poll(); out = []
        for _ in range(n):
            ident = c.qw[2].pop(0); k = c.q[2].pop(0); out.append((ident, [c.q[2].pop(0) for _ in range(k)]))
        assert not c.qw[2] and not c.q[2]; return out
    await c.go(L['tx_a'], 0); await c.go(L['tx_b'], 1); await c.go(L['rx_c'], 2); await c.clk(1400)
    # one frame from node A; node C acknowledges it
    d1 = [0xDE, 0xAD, 0xBE, 0xEF]
    await c.send(0, fr(0x123, d1)); assert await c.recv(0, 1) == [0]
    await c.clk(1300); assert mon.frames == [(0x123, d1, True, True, True)] and await heard(1) == [(0x123, d1)]
    # a frame from outside; while it is on the bus A and B are each given one, so they start in the same instant
    d2, da, db = [1, 2, 3], [0x55] * 8, [0x00, 0xFF]
    ext.send(devices.can_bits(0x7A5, d2), c.cyc + 300); await c.clk(600)
    await c.send(0, fr(0x65A, da)); await c.send(1, fr(0x659, db))
    assert await c.recv(1, 1) == [0] and await c.recv(0, 1) == [0]; await c.clk(1300)
    assert mon.frames[1:] == [(0x7A5, d2, True, True, True), (0x659, db, True, True, True), (0x65A, da, True, True, True)], mon.frames
    assert await heard(3) == [(0x7A5, d2), (0x659, db), (0x65A, da)]
    if wave is not None:
        open(os.environ['CANWAVE'], 'w').write(''.join(f'{a} {b} {x} {v}\n' for a, b, x, v in wave)); wave = None
    assert (await c.flags()) & 0x8F == 0x05      # sig 1 from the receiver, sig 4 from the node that lost; not late
    # every field full of stuff bits, and an empty frame
    d3 = [0x00, 0xFF, 0x00, 0xFF, 0xFF, 0x00, 0x1F]
    await c.send(0, fr(0x000, d3)); assert await c.recv(0, 1) == [0]
    await c.send(1, fr(0x7FF, [])); assert await c.recv(1, 1) == [0]; await c.clk(1300)
    assert mon.frames[4:] == [(0x000, d3, True, True, True), (0x7FF, [], True, True, True)] and await heard(2) == [(0x000, d3), (0x7FF, [])]
    # a frame from outside with one CRC bit wrong: the receiver stays silent and says so
    ext.send(devices.can_bits(0x321, [9, 8, 7], spoil=6), c.cyc + 300); await c.clk(300 + 120 * 80)
    assert mon.frames[6] == (0x321, [9, 8, 7], False, False, True) and (await c.flags()) & 2
    assert await heard(1) == [(0x321, [9, 8, 7])]
    assert not mon.errors and (await c.flags()) & 0x80 == 0
    # sigrok's CAN decoder reads the same wire: identifier, length, data and acknowledge of all seven frames
    got = c.decode([0], 'can:can_rx=0:nominal_bitrate=500000:sample_point=70', 'can=id:dlc:data:ack-slot', tape=line[:c.cyc - 600])
    want = [x for i, d, _, ack, _ in mon.frames for x in [f'Identifier: {i} (0x{i:x})', f'Data length code: {len(d)}'] + [f'Data byte {k}: 0x{b:02x}' for k, b in enumerate(d)] + ['ACK slot: ' + ('ACK' if ack else 'NACK')]]
    assert got is None or got == want, (got, want)
    # no receiver: the frame goes out whole and nobody acknowledges
    await c.kill(); await c.trace_setup(split=16); await c.go(L['tx_a'], 0); await c.clk(1400)
    await c.send(0, fr(0x2AA, [0x42])); assert await c.recv(0, 1) == [1]; await c.clk(1300)
    assert mon.frames[7] == (0x2AA, [0x42], True, False, True) and (await c.flags()) & 0x80 == 0

@cocotb.test()
async def spi_all_modes(dut):
    c = Chip(dut); await c.start(lat=11); c.tape = []; R = random.Random(1)
    for mode, (A, B, IDLE) in enumerate([(0, 1, 0), (1, 0, 0), (1, 0, 1), (0, 1, 1)]):
        cpha = mode & 1; cpol = mode >> 1
        await c.kill(); L = await c.load('spi', A=A, B=B, IDLE=IDLE, HALF=12); await c.go(L['spi']); await c.clk(60)
        reply = [R.randrange(256) for _ in range(5)]; tx = [R.randrange(256) for _ in range(5)]
        got = []; st = dict(p=(cpol, 1), n=0, sh=0)
        bits = [b >> i & 1 for b in reply for i in range(7, -1, -1)]
        def dev():
            sck, cs, mosi = c.chip & 1, c.chip >> 3 & 1, c.chip >> 1 & 1; p, pcs = st['p']; st['p'] = (sck, cs)
            if cs: c.drive(2, None); return
            if pcs and not cpha: c.drive(2, bits[0])
            if sck != p:
                if (sck != cpol) != bool(cpha):                             # sampling edge
                    st['sh'] = st['sh'] << 1 & 255 | mosi; st['n'] += 1
                    if st['n'] % 8 == 0: got.append(st['sh'])
                elif st['n'] < 40: c.drive(2, bits[st['n']])
        c.hooks = [dev]
        await c.send(0, [5] + tx); r = await c.recv(0, 5); await c.clk(80)
        assert got == tx and r == reply, (mode, got, tx, r, reply); c.hooks = []
        st = f'spi:clk=0:mosi=1:miso=2:cs=3:cpol={mode >> 1}:cpha={mode & 1}'             # sigrok's SPI decoder, told the mode
        so, si = c.decode([0, 1, 2, 3], st, 'spi=mosi-data'), c.decode([0, 1, 2, 3], st, 'spi=miso-data'); c.tape = []
        assert so is None or (so == [f'{x:02X}' for x in tx] and si == [f'{x:02X}' for x in reply]), (mode, so, si)
    assert (await c.flags()) & 0xE0 == 0

@cocotb.test()
async def spi_at_10_mhz(dut):
    """fw/spi_fast.s: six cycles to the bit.  The controller reads each answer two bits after it asked, since the way
    out to the pin and back into the history (LAT + 4 cycles) is longer than a bit."""
    c = Chip(dut); await c.start(lat=11); c.tape = []; R = random.Random(10)
    L = await c.load('spi_fast')
    for k, n in enumerate((12, 1, 5, 12)):
        reply = [R.randrange(256) for _ in range(n)]; tx = [R.randrange(256) for _ in range(n)]
        got = []; st = dict(p=(0, 0), n=0, sh=0, edges=[], sel=False)
        bits = [b >> i & 1 for b in reply for i in range(7, -1, -1)]
        def dev():
            sck, cs, mosi = c.chip & 1, c.chip >> 3 & 1, c.chip >> 1 & 1; p, pcs = st['p']; st['p'] = (sck, cs)
            if cs: st['sel'] = False; c.drive(2, None); return
            if pcs: st['sel'] = True; c.drive(2, bits[0])                  # selected by CS falling, not by a pin nobody drives yet
            if sck != p and st['sel']:
                st['edges'].append(len(c.tape))
                if sck:                                                     # rising: the device samples
                    st['sh'] = st['sh'] << 1 & 255 | mosi; st['n'] += 1
                    if st['n'] % 8 == 0: got.append(st['sh'])
                elif st['n'] < 8 * n: c.drive(2, bits[st['n']])              # falling: its next bit
        c.hooks = [dev]
        await c.send(0, [n] + tx)
        if k == 0: await c.go(L['spif'])                  # the first burst is in the FIFO before the program starts
        r = await c.recv(0, n); await c.clk(80)
        assert got == tx and r == reply, (n, got, tx, r, reply); c.hooks = []
        e = st['edges']; gaps = [b - a for a, b in zip(e, e[1:])]
        assert len(e) == 16 * n and all(g == 3 for i, g in enumerate(gaps) if i % 16 != 15), gaps[:40]      # 10 MHz inside every byte
        if k == 0: assert all(g == 3 for g in gaps), gaps                                                  # and, with the bytes at hand, between them
        so, si = c.decode([0, 1, 2, 3], 'spi:clk=0:mosi=1:miso=2:cs=3:cpol=0:cpha=0', 'spi=mosi-data'), c.decode([0, 1, 2, 3], 'spi:clk=0:mosi=1:miso=2:cs=3:cpol=0:cpha=0', 'spi=miso-data'); c.tape = []
        assert so is None or (so == [f'{x:02X}' for x in tx] and si == [f'{x:02X}' for x in reply]), (n, so, si)
    assert (await c.flags()) & 0xE0 == 0

@cocotb.test()
async def spi_target(dut):
    """fw/spi_target.s as the test always ran it (1.9 MHz, latency 9), then at 5 MHz with latency 6: each bit is on the
    line ten cycles after the rising edge before it, two cycles ahead of the edge that reads it.  Then with a clock
    that stops between bytes and has short high and long low halves."""
    c = Chip(dut); await c.start(lat=9); L = await c.load('spi_target'); R = random.Random(11)
    c.drive(3, 1); c.drive(0, 0); await c.go(L['target']); await c.clk(60)
    async def burst(tx, hi, lo, nbits=None, gap=0):
        c.drive(3, 0); await c.clk(20); r = 0; k = 0
        for b in tx:
            for i in range(7, -1, -1):
                if nbits is not None and k >= nbits: break
                c.drive(1, b >> i & 1); await c.clk(lo); r = r << 1 | c.pin(2); c.drive(0, 1); await c.clk(hi); c.drive(0, 0); k += 1
            await c.clk(gap)
        await c.clk(16); c.drive(3, 1); await c.clk(48); return r
    for lat, hi, lo, gap in ((9, 16, 16, 0), (6, 6, 6, 0), (6, 3, 9, 7)):
        await c.wr(1, [lat]); c.lat = lat; await c.clk(40)
        await c.send(0, [0xDE, 0xAD, 0xBE]); assert await burst([0x12, 0x34, 0x56], hi, lo, gap=gap) == 0xDEADBE
        assert await c.recv(0, 3) == [0x12, 0x34, 0x56]
        await burst([0xff], hi, lo, nbits=3)                                    # abandoned after three clocks
        await c.send(0, [0x77]); assert await burst([0x9A], hi, lo) == 0x77     # and it starts clean
        assert await c.recv(0, 1) == [0x9A]
        tx = [R.randrange(256) for _ in range(12)]; rx = [R.randrange(256) for _ in range(12)]
        await c.send(0, rx); c.tape = []; assert await burst(tx, hi, lo, gap=gap) == int.from_bytes(bytes(rx), 'big'); assert await c.recv(0, 12) == tx
        so, si = (c.decode([0, 1, 2, 3], 'spi:clk=0:mosi=1:miso=2:cs=3:cpol=0:cpha=0', 'spi=' + x) for x in ('mosi-data', 'miso-data')); c.tape = None
        assert so is None or (so == [f'{x:02X}' for x in tx] and si == [f'{x:02X}' for x in rx]), (so, si)
    assert await c.flags() == 0x10

@cocotb.test()
async def spi_flash_emulator(dut):
    """fw/flash.s: the chip as a 25-series SPI flash memory at 4 MHz, a kilobyte of it, kept in the data memory.  A
    controller identifies it (RDID), asks whether it is busy (RDSR) and reads from even and odd addresses, one byte
    and many; a command the part does not have is met with silence; a read is cut off by CS in the middle of a byte;
    and the board's computer changes four bytes from the side, which the next read finds.  sigrok's SPI flash
    decoder, told it is looking at a Macronix MX25L1605D, reads the same wires."""
    R = random.Random(12); rom = [R.randrange(256) for _ in range(1024)]
    c = Chip(dut); await c.start(lat=8); await c.trace_setup(split=256); L = await c.load('flash')
    await c.mem_write(0, [rom[4 * i] << 8 | rom[4 * i + 1] | rom[4 * i + 2] << 24 | rom[4 * i + 3] << 16 for i in range(256)])
    c.drive(3, 1); c.drive(0, 0); c.drive(1, 1); await c.go(L['flash']); await c.clk(60)
    async def xfer(tx, n, hi=7, lo=8, cut=None):
        """CS low, the bytes of tx, then n more with MOSI high; what MISO said during those n."""
        c.drive(3, 0); await c.clk(20); r = []; k = 0
        for j, b in enumerate(list(tx) + [0xff] * n):
            v = 0
            for i in range(7, -1, -1):
                if cut is not None and k >= cut: break
                c.drive(1, b >> i & 1); await c.clk(lo); v = v << 1 | c.pin(2); c.drive(0, 1); await c.clk(hi); c.drive(0, 0); k += 1
            if j >= len(tx): r.append(v)
        await c.clk(16); c.drive(3, 1); await c.clk(40); return r
    c.tape = []
    assert await xfer([0x9f], 3) == [0xc2, 0x20, 0x15]
    assert await xfer([0x05], 2) == [0, 0]
    reads = ((0, 5), (0x101, 4), (3, 9), (0x3f0, 16), (0x2aa, 1), (0x155, 1))
    for a, n in reads: assert await xfer([3, 0, a >> 8, a & 255], n) == rom[a:a + n], hex(a)
    tape, c.tape = c.tape, None
    want = [f'Read data (addr 0x{a:06x}, {n} bytes): ' + ' '.join(f'{x:02x}' for x in rom[a:a + n]) for a, n in reads]
    assert await xfer([0x06], 2) == [0xff, 0xff]                              # WREN: this part cannot be written, and says nothing
    await xfer([3, 0, 0, 0x10], 4, cut=45)                                    # cut off in the middle of the second byte
    assert await xfer([3, 0, 0, 0x10], 2) == rom[16:18]                       # and it starts clean
    rom[0x20:0x24] = [0xde, 0xad, 0xbe, 0xef]; await c.mem_write(8, [0xdead | 0xbeef << 16])
    assert await xfer([3, 0, 0, 0x1f], 6) == rom[0x1f:0x25]
    assert await xfer([3, 0, 1, 0x00], 3, hi=6, lo=7) == rom[0x100:0x103]     # 4.6 MHz: one cycle to spare
    fl = await c.flags(); assert fl & 0xE0 == 0, hex(fl)
    seen = c.decode([0, 1, 2, 3], 'spi:clk=0:mosi=1:miso=2:cs=3:cpol=0:cpha=0,spiflash:chip=macronix_mx25l1605d', 'spiflash', tape=tape)
    if seen is not None:
        assert seen[1:4] == ['Manufacturer ID: 0xc2', 'Memory type: 0x20', 'Device ID: 0x15'] and 'No write operation in progress.' in seen, seen[:8]
        assert [x for x in seen if x.startswith('Read data (addr')] == want, [x for x in seen if x.startswith('Read data (addr')]

class I2CMaster:
    def __init__(s, c, h): s.c, s.h = c, h
    async def low(s, k): s.c.drive(k, 0); await s.c.clk(s.h)
    async def rel(s, k):
        s.c.drive(k, None)
        await s.c.clk(1)
        while k == 0 and not s.c.pin(0): await s.c.clk()
        await s.c.clk(s.h)
    async def start(s): await s.rel(1); await s.rel(0); await s.low(1); await s.low(0)
    async def stop(s): await s.low(1); await s.rel(0); await s.rel(1)
    async def bit(s, b):
        await (s.rel(1) if b else s.low(1)); await s.rel(0); v = s.c.pin(1); await s.low(0); return v
    async def wr(s, x):
        for i in range(7, -1, -1): await s.bit(x >> i & 1)
        return await s.bit(1)
    async def rd(s, ack):
        v = 0
        for _ in range(8): v = v << 1 | await s.bit(1)
        await s.bit(0 if ack else 1); return v

@cocotb.test()
async def i2c_target(dut):
    c = Chip(dut); await c.start(od=3); L = await c.load('i2c_target'); await c.go(L['target']); m = I2CMaster(c, 30)
    await c.clk(60)
    await m.start(); assert await m.wr(0xA0) == 0; assert await m.wr(0x5A) == 0; assert await m.wr(0xC3) == 0
    await c.send(0, [0x11, 0xF0])
    await m.start(); assert await m.wr(0xA1) == 0                           # repeated START, now reading
    assert await m.rd(True) == 0x11; assert await m.rd(False) == 0xF0; await m.stop()
    await m.start(); assert await m.wr(0x42) == 1; await m.stop()           # someone else's address
    await m.start()                                                        # STOP in the middle of a byte
    for b in (1, 0, 1): await m.bit(b)
    await m.stop()
    await m.start(); assert await m.wr(0xA0) == 0; assert await m.wr(0x99) == 0; await m.stop()
    assert await c.recv(0, 3) == [0x5A, 0xC3, 0x99]
    assert (await c.flags()) & 0xE0 == 0

@cocotb.test()
async def i2c_controller(dut):
    """Against an EEPROM-like device model that stretches the clock."""
    await i2c_controller_body(dut, False)

@cocotb.test()
async def i2c_from_systemverilog(dut):
    """The same test, with the controller compiled from sv/i2c.sv."""
    await i2c_controller_body(dut, True)

async def i2c_controller_body(dut, sv):
    c = Chip(dut); await c.start(od=3, lat=15); c.tape = []
    s = dict(scl=1, sda=1, on=False, n=0, sh=0, st='idle', mem=[], rd=[0x3C, 0x81], hold=0, hang=False, addr=None, out=None)
    def dev():
        bus = c.chip & (c.ext | ~c.exten); scl, sda = bus & 1, bus >> 1 & 1; p, q = s['scl'], s['sda']; s['scl'], s['sda'] = scl, sda
        if s['hold']:
            s['hold'] -= not s['hang']
            if not s['hold']: c.drive(0, None)
        if scl and p and sda != q:
            if sda: s['st'] = 'idle'; c.drive(1, None)
            else: s.update(st='addr', n=0, sh=0)
            return
        if s['st'] == 'idle': return
        if scl and not p:
            if s['n'] < 8: s['sh'] = s['sh'] << 1 & 255 | sda
            elif s['st'] == 'read' and sda: s['st'] = 'end'
            s['n'] += 1
        if p and not scl:
            if s['n'] == 8:
                if s['st'] == 'addr': s['addr'] = s['sh']; ok = s['sh'] >> 1 == 0x50
                elif s['st'] == 'write': s['mem'].append(s['sh']); ok = True
                else: ok = False
                c.drive(1, 0 if ok else None)
                if s['st'] == 'addr' and not ok: s['st'] = 'end'
                c.drive(0, 0); s['hold'] = 90
            elif s['n'] == 9:
                s['n'] = 0; c.drive(1, None)
                if s['st'] == 'addr': s['st'] = 'read' if s['addr'] & 1 else 'write'
            if s['st'] == 'read' and s['n'] < 8:
                if s['n'] == 0: s['out'] = s['rd'].pop(0)
                c.drive(1, None if s['out'] >> (7 - s['n']) & 1 else 0)
    c.hooks = [dev]
    if sv: await c.load_sv('i2c', Q=24, LIMIT=9000); L = dict(ctrl=0)
    else: L = await c.load('i2c', Q=24, LIMIT=9000)
    await c.go(L['ctrl']); await c.clk(50)
    await c.send(0, [3, 0xA0, 0x12, 0xEF]); assert await c.recv(0, 1) == [0]; assert s['mem'] == [0x12, 0xEF]
    await c.send(0, [3, 0xA1]); assert await c.recv(0, 3) == [0x3C, 0x81, 0]
    await c.send(0, [2, 0x42, 0x99]); assert await c.recv(0, 1) == [1]      # nobody home: the unsent byte is taken off the queue
    await c.send(0, [2, 0xA0, 0x77]); assert await c.recv(0, 1) == [0]; assert s['mem'] == [0x12, 0xEF, 0x77]
    s['hang'] = True                                                        # clock held low for good
    await c.kill(); await c.go(L['ctrl']); await c.clk(50)
    await c.send(0, [2, 0xA0, 0x55]); assert await c.recv(0, 1) == [2]
    assert (await c.flags()) & 0xE0 == 0
    got = c.decode([0, 1], 'i2c:scl=0:sda=1', 'i2c=address-read:address-write:data-read:data-write:nack')   # and sigrok's reading of the two wires
    want = ['Write', 'Address write: 50', 'Data write: 12', 'Data write: EF', 'Read', 'Address read: 50', 'Data read: 3C', 'Data read: 81', 'NACK',
            'Write', 'Address write: 21', 'NACK', 'Write', 'Address write: 50', 'Data write: 77', 'Write', 'Address write: 50']
    assert got is None or got == want, got

def fcs(d): return zlib.crc32(bytes(d)).to_bytes(4, 'little')

@cocotb.test()
async def ethernet_10base_t(dut):
    c = Chip(dut); await c.start(lat=16); L = await c.load('eth'); R = random.Random(5)
    await c.trace_setup(split=384)                                          # words 0..383 hold a received frame
    c.set_ui(0, 0); await c.go(L['eth']); await c.clk(80)
    frame = [0xff] * 6 + [2, 0, 0, 0, 0, 1] + [8, 0] + [R.randrange(256) for _ in range(46)]
    wave = []; c.hooks = [lambda: wave.append(c.uo & 3)]
    async def feed():
        await c.xfer([0x90, 0, len(frame)] + frame[:14], half=2); k = 14
        while k < len(frame):
            n = min((await c.rd(0x1c))[0], len(frame) - k)
            if n: await c.xfer([0x90] + frame[k:k+n], half=2); k += n
    await feed(); await c.clk(1200); c.hooks = []
    i = next(k for k, w in enumerate(wave) if w)                            # first driven half bit
    bits = []; i -= 3 if wave[i] == 1 else 0                                # preamble starts with a 1: low, high
    while i + 5 < len(wave):
        a, b = wave[i:i+3], wave[i+3:i+6]
        if len(set(a)) > 1 or len(set(b)) > 1 or a[0] == b[0]: break
        assert {a[0], b[0]} == {1, 2}, 'pair is complementary'; bits.append(int(b[0] == 1)); i += 6
    by = [sum(b << j for j, b in enumerate(bits[k:k+8])) for k in range(0, len(bits) - 7, 8)]
    k = by.index(0xD5); assert k >= 7 and set(by[:k]) == {0x55}, by[:12]
    assert by[k+1:k+1+len(frame)] == frame; assert bytes(by[k+1+len(frame):][:4]) == fcs(frame)
    assert (await c.flags()) & 0xE0 == 0
    # receive: a good frame, then one with a flipped bit
    async def line(data, start=0):
        bs = [b >> j & 1 for b in [0x55] * 7 + [0xD5] + data for j in range(8)]
        for b in bs: c.set_ui(0, 1 - b); await c.clk(3); c.set_ui(0, b); await c.clk(3)
        c.set_ui(0, 1); await c.clk(18); c.set_ui(0, 0); await c.clk(200)
    async def frame_in():
        n = (await c.recv(1, 1, words=True))[0]
        return [x for w in await c.mem_read(0, (n + 3) // 4) for x in w.to_bytes(4, 'little')][:n]
    short = [R.randrange(256) for _ in range(11)]; good = short + list(fcs(short))        # an odd length
    await line(good); assert await frame_in() == good; assert (await c.flags()) & 0xEF == 1
    await c.wr(0, [2]); bad = list(good); bad[3] ^= 4
    await line(bad); assert await frame_in() == bad; assert (await c.flags()) & 0xEF == 2
    # transmit from the data memory: the frame that just came in goes out again without leaving the chip (the chip
    # adds the FCS again), then a full-size one and one of odd length that the host wrote there; the host port is idle
    def on_wire(wave):
        i = next(k for k, w in enumerate(wave) if w); bits = []; i -= 3 if wave[i] == 1 else 0
        while i + 5 < len(wave):
            a, b = wave[i:i+3], wave[i+3:i+6]
            if len(set(a)) > 1 or len(set(b)) > 1 or a[0] == b[0]: break
            assert {a[0], b[0]} == {1, 2}, 'pair is complementary'; bits.append(int(b[0] == 1)); i += 6
        by = [sum(b << j for j, b in enumerate(bits[k:k+8])) for k in range(0, len(bits) - 7, 8)]
        k = by.index(0xD5); assert k >= 7 and set(by[:k]) == {0x55}, by[:12]
        return by[k+1:]
    async def from_memory(n):
        wave = []; c.hooks = [lambda: wave.append(c.uo & 3)]
        await c.send(2, [n >> 8, n & 255]); await c.clk(n * 48 + 1400); c.hooks = []; return on_wire(wave)
    await line(good); assert await frame_in() == good; assert await from_memory(len(short)) == good
    for n in (61, 300 if os.environ.get('GATES') == 'yes' else 1514):
        fr = [R.randrange(256) for _ in range(n)]; fr += [0] * (-n % 4)
        await c.mem_write(0, [int.from_bytes(bytes(fr[k:k+4]), 'little') for k in range(0, len(fr), 4)])
        assert await from_memory(n) == fr[:n] + list(fcs(fr[:n])), n
    assert (await c.flags()) & 0xE0 == 0
    # a sender with a clock of its own: 100 ppm off either way, at any phase, every edge up to 8 ns early or late
    async def line_free(data, ppm, jitter, phase):
        bs = [b >> j & 1 for b in [0x55] * 7 + [0xD5] + data for j in range(8)]; h = 3 * (1 + ppm * 1e-6); j = jitter / (1000 / 60)
        ev = [(k * h + R.uniform(-j, j), lv) for k, lv in enumerate(x for b in bs for x in (1 - b, b))]
        ev += [(2 * len(bs) * h, 1), (2 * len(bs) * h + 18, 0)]; x0 = c.cyc + 1 + phase
        for tm, lv in ev:
            while c.cyc < x0 + tm: await c.clk()
            c.set_ui(0, lv)
        await c.clk(200)
    JIT = float(os.environ.get('ETH_JITTER', 8)); lost = 0
    for k in range(int(os.environ.get('ETH_FRAMES', 8))):
        body = [R.randrange(256) for _ in range(60)]; good = body + list(fcs(body))       # 64 bytes, the shortest frame there is
        await c.wr(0, [2]); await line_free(good, (100, -100)[k & 1], JIT, R.random())
        got = await frame_in(); fl = (await c.flags()) & 0xEF
        lost += got != good or fl != 1
    if os.environ.get('ETH_JITTER'): dut._log.info(f'10BASE-T receive, sender unlocked, +-{JIT} ns: {lost} frames lost')
    else: assert lost == 0, lost
    n = 300 if os.environ.get('GATES') == 'yes' else 1514                       # gate level: a shorter one, to save an hour
    await c.wr(0, [2]); big = [R.randrange(256) for _ in range(n)]; big += list(fcs(big))      # the largest frame there is
    await line(big); assert await frame_in() == big; assert (await c.flags()) & 0xEF == 1

def usb_bits(data, crc=True):
    """Bits after SYNC, with CRC16 (reference: bitwise, from the USB 2.0 definition) and stuffing."""
    r = 0xffff; body = list(data)
    for b in data[1:]:
        for i in range(8): r = r >> 1 ^ (0xA001 if (r ^ b >> i) & 1 else 0)
    if crc: r ^= 0xffff; body += [r & 255, r >> 8]
    out = []; ones = 0
    for b in [0x80] + body:
        for i in range(8):
            v = b >> i & 1; out.append(v); ones = ones + 1 if v else 0
            if ones == 6: out.append(0); ones = 0
    return out, body

@cocotb.test()
async def usb_low_speed(dut):
    c = Chip(dut); await c.start(lat=16); c.tape = []; L = await c.load('usb_ls'); await c.go(L['usb']); c.drive(0, 0); c.drive(1, 1); await c.clk(100)
    pkt = [0xC3, 0x80, 0x06, 0xff, 0xff, 0x3f, 0x00]
    c.drive(0, None); c.drive(1, None); wave = []; c.hooks = [lambda: wave.append(c.chip & 3 if int(dut.uio_oe.value) & 3 == 3 else None)]
    await c.send(0, [len(pkt)] + pkt); await c.clk(40 * 130); c.hooks = []
    w = [x for x in wave if x is not None]; sym = [w[i] for i in range(20, len(w), 40)]
    f = await c.flags(); assert not f & 0xE0, hex(f)
    assert all(len(set(w[i:i+40])) == 1 for i in range(0, len(w), 40))
    bits, _ = usb_bits(pkt); lvl = 2; exp = [2]
    for b in bits: lvl = lvl if b else 3 - lvl; exp.append(lvl)
    assert sym == exp + [0, 0, 2, ], (sym, exp)
    # its own receiver heard it too, through the pads
    _, body = usb_bits(pkt); assert await c.recv(1, len(body)) == body; assert (await c.flags()) & 0xEF == 1
    # receive from a device whose clock is 1.5% off, as low speed allows
    for per in (39.4, 40.6):
        await c.wr(0, [2]); bits, body = usb_bits([0x4B, 0xff, 0x7f, 0x00, 0xfe]); lvl = 2; t = 0.0
        async def put(v):
            nonlocal t
            c.drive(0, v & 1); c.drive(1, v >> 1); t += per; await c.clk(int(t)); t -= int(t)
        await put(2)
        for b in bits: lvl = lvl if b else 3 - lvl; await put(lvl)
        for v in (0, 0, 2, 2, 2): await put(v)
        assert await c.recv(1, len(body)) == body; assert (await c.flags()) & 0xEF == 1
    got = c.decode([0, 1], 'usb_signalling:dp=0:dm=1:signalling=low-speed,usb_packet:signalling=low-speed', 'usb_packet')   # sigrok's USB decoders
    assert got is None or [x for x in got if '[' in x] == ['DATA0 [ 80 06 FF FF 3F 00 ]', 'DATA1 [ FF 7F 00 FE ]', 'DATA1 [ FF 7F 00 FE ]'], got

@cocotb.test()
async def autobaud_by_race(dut):
    c = Chip(dut); await c.start(); H = [480, 240, 80, 40]; text = b'The thread is spun, measured and cut.'
    for k in (3, 1, 0, 2):
        await c.kill(); c.set_ui(0, 1)
        L = await c.load('autobaud', **{f'H{i}': h for i, h in enumerate(H)}); await c.go(L['judge']); await c.clk(300)
        await uart_send(c, 0, text[:14], H[k]); await c.poll(); n = [len(c.q[i]) for i in range(4)]
        assert [i for i in range(4) if n[i]] == [k], (k, n)
        got = bytes(await c.recv(k, n[k])); assert text[:14].endswith(got) and len(got) >= 8, got
        assert (await c.flags()) & 0x80 == 0

@cocotb.test()
async def three_at_once(dut):
    """UART, SPI controller and I2C target together, on one shared issue slot."""
    c = Chip(dut); await c.start(lat=15, od=0x30); R = random.Random(9)
    U = await c.load('uart', BIT=52); S = await c.load('spi', at=64, HALF=16, SCK=0, MOSI=1, MISO=2, CS=3)
    I = await c.load('i2c_target', at=128, SCL=4, SDA=5)
    await c.go(U['uart'], 0); await c.go(S['spi'], 1); await c.go(I['target'], 2); await c.clk(80)
    c.hooks = [lambda: c.drive(2, c.chip >> 1 & 1)]                          # SPI wired back to itself
    class M(I2CMaster):
        async def low(s, k): await super().low(k)
    def drive(k, v, f=c.drive): f(k + 4 if k < 2 else k, v)
    class View:                                                             # the same master, on pins 4 and 5
        clk = c.clk
        def drive(s, k, v): c.drive(k + 4, v)
        def pin(s, k): return c.pin(k + 4)
    async def i2c():
        m = I2CMaster(View(), 40); await m.start(); assert await m.wr(0xA0) == 0
        for b in (1, 2, 3, 4): assert await m.wr(b) == 0
        await m.stop()
    msg = bytes(R.randrange(256) for _ in range(8)); t1 = cocotb.start_soon(uart_recv(c, lambda: c.uo & 1, 8, 52)); t2 = cocotb.start_soon(i2c())
    t3 = cocotb.start_soon(uart_send(c, 0, msg[::-1], 52))
    await c.send(0, msg); await c.send(1, [8] + list(msg))
    assert bytes(await t1) == msg; await t2; await t3
    assert bytes(await c.recv(0, 8)) == msg[::-1]; assert bytes(await c.recv(1, 8)) == msg; assert await c.recv(2, 4) == [1, 2, 3, 4]
    assert (await c.flags()) & 0xE0 == 0

@cocotb.test()
async def self_test_on_internal_wires(dut):
    """The unmodified I2C controller talks to the unmodified I2C target inside the chip. No pad moves."""
    c = Chip(dut); await c.start(lat=16); C = await c.load('i2c'); T = await c.load('i2c_target', at=96)
    W = await c.load('on_wires', at=160, A=C['ctrl'], B=T['target'])
    await c.go(W['a'], 1); await c.go(W['b'], 2); await c.clk(100)
    await c.send(1, [4, 0xA0, 0xC1, 0x07, 0x40]); assert await c.recv(1, 1) == [0]; assert await c.recv(2, 3) == [0xC1, 0x07, 0x40]
    await c.send(2, [0xAB, 0xCD]); await c.send(1, [3, 0xA1]); assert await c.recv(1, 3) == [0xAB, 0xCD, 0]
    await c.send(1, [2, 0x20]); assert await c.recv(1, 1) == [1]
    assert int(dut.uio_oe.value) == 0; assert (await c.flags()) & 0xE0 == 0

@cocotb.test()
async def eeprom_emulator(dut):
    """An I2C EEPROM whose contents live in the data memory, with the host looking in from the side."""
    c = Chip(dut); await c.start(od=3, lat=14); c.tape = []; L = await c.load('eeprom'); m = I2CMaster(c, 30)
    await c.mem_write(0, [0] * 128)                                          # the 256 bytes, one per half word
    await c.mem_write(8, [0x00BB00AA, 0x00DD00CC])                           # bytes 16..19, put there by the host
    await c.go(L['ee']); await c.clk(60)
    await m.start(); assert await m.wr(0xA0) == 0; assert await m.wr(0x40) == 0
    for b in (0xDE, 0xAD, 0xBE, 0xEF): assert await m.wr(b) == 0
    await m.stop()
    await m.start(); assert await m.wr(0xA0) == 0; assert await m.wr(0x41) == 0           # set the address,
    await m.start(); assert await m.wr(0xA1) == 0                                          # then read on from it
    assert [await m.rd(True), await m.rd(True), await m.rd(False)] == [0xAD, 0xBE, 0xEF]; await m.stop()
    await m.start(); assert await m.wr(0xA0) == 0; assert await m.wr(0x10) == 0
    await m.start(); assert await m.wr(0xA1) == 0
    assert [await m.rd(True), await m.rd(True), await m.rd(True), await m.rd(False)] == [0xAA, 0xBB, 0xCC, 0xDD]; await m.stop()
    await m.start(); assert await m.wr(0x42) == 1; await m.stop()                          # another device's address
    w = await c.mem_read(0x20, 2); assert [w[0] & 255, w[0] >> 16 & 255, w[1] & 255, w[1] >> 16 & 255] == [0xDE, 0xAD, 0xBE, 0xEF]
    assert (await c.flags()) & 0xE0 == 0
    got = c.decode([0, 1], 'i2c:scl=0:sda=1,eeprom24xx', 'eeprom24xx')                          # sigrok's decoder for 24xx EEPROMs
    assert got is None or [x for x in got if '(' in x] == ['Page write (addr=40, 4 bytes): DE AD BE EF', 'Sequential random read (addr=41, 3 bytes): AD BE EF',
                                                          'Sequential random read (addr=10, 4 bytes): AA BB CC DD'], got

def i2c_decode(recs, scl=0, sda=1):
    """I2C bytes from recorded pin levels: [(time of the ninth clock, byte, acknowledged)], and 'S'/'P' marks."""
    out = []; p = None; n = 0; v = 0
    for t, kind, d in recs:
        if kind != 0 or t is None: continue
        c, a = d >> scl & 1, d >> sda & 1
        if p is not None:
            if p[0] and c and p[1] and not a: out.append((t, 'S')); n = 0; v = 0
            elif p[0] and c and not p[1] and a: out.append((t, 'P'))
            elif not p[0] and c:
                if n < 8: v = v << 1 | a; n += 1
                else: out.append((t, v, not a)); n = 0; v = 0
        p = (c, a)
    return out

@cocotb.test()
async def trace_with_a_program_as_trigger(dut):
    """The trace runs as a ring; a twelve-line sniffer thread freezes it when an I2C address gets no answer."""
    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../tools')); from tape import to_vcd, describe
    c = Chip(dut); await c.start(od=3, lat=14)
    E = await c.load('eeprom'); S = await c.load('trig_nack', at=96); m = I2CMaster(c, 30)
    await c.mem_write(0, [0x00110022] * 8)
    await c.trace_setup(pins=0x0003, drive=0x0003, wrap=True, mark=True, split=384, post=6)   # a ring of 128 records
    await c.go(E['ee'], 0); await c.go(S['sniff'], 1); await c.clk(60)
    for k in range(6):                                                       # enough traffic to go round the ring
        await m.start(); assert await m.wr(0xA0) == 0; assert await m.wr(k) == 0
        await m.start(); assert await m.wr(0xA1) == 0; await m.rd(True); await m.rd(False); await m.stop()
    wp, rp, st = await c.trace_state(); assert st & 0xC == 0, 'still running'
    await m.start(); assert await m.wr(0x84) == 1; await m.stop()             # nobody at 0x42
    await m.start(); assert await m.wr(0xA0) == 0; await m.stop()             # this comes too late to be recorded
    wp, rp, st = await c.trace_state(); assert st & 0x8, 'frozen'
    await c.poll(ack=False); recs = [r for r in c.trace if r[0] is not None]
    assert 90 <= len(recs) <= 127, 'the ring went round: only the last records are left'
    k = next(i for i, r in enumerate(recs) if r[1] == 3 and r[2] >> 13 == 2)   # the freeze mark
    assert len(recs) - 1 - k == 6, 'six records after the trigger'
    assert recs[k - 1][1] == 9 and recs[k - 1][2] == 0x84 and recs[k - 1][0] == recs[k][0]   # a word on channel 1 (frame 1)
    bus = i2c_decode(recs[:k + 1]); last = [x for x in bus if x[1] not in ('S', 'P')][-1]
    assert last[1:] == (0x84, False) and last[0] == recs[k][0], 'the mark carries the time of the ninth clock edge'
    assert [x[1] for x in bus][-3:] == ['P', 'S', 0x84], 'the end of the transfer before it is there too'
    to_vcd(recs, 'trace.vcd', names=dict(uio0='SCL', uio1='SDA'))
    dut._log.info('last records: ' + ' | '.join(describe(r).strip() for r in recs[k - 3:k + 1]))

@cocotb.test()
async def record_on_chip_replay_in_model(dut):
    """Record a session, then run the reference model from the recording: it must do exactly what the chip did."""
    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../tools')); from replay import Session
    from moasm import Asm
    c = Chip(dut); await c.start(lat=12)
    # 1. UART, both directions: the model gets the pin edges and what the transmitter found in its FIFO
    with open(f'{os.path.dirname(__file__)}/../fw/uart.s') as f: prog = Asm(f.read(), defs=dict(BIT=26))
    L = await c.load('uart', BIT=26)
    await c.trace_setup(pins=0x0100, drive=0x0100, fifo=True, mark=True)
    await c.go(L['uart']); await c.clk(100)
    a, b = b'spun', b'cut!'
    t = cocotb.start_soon(uart_recv(c, lambda: c.uo & 1, len(a), 26)); await c.send(0, a)
    await uart_send(c, 0, b, 26); assert bytes(await t) == a
    await c.clk(400); await c.poll(); assert bytes(c.q[0]) == b
    s = Session(prog.words, c.trace, lat=12, pin_mask=0x0100, drive_mask=0x0100); s.run()
    assert len([r for r in s.thread if 4 <= r[1] < 8]) == 4 and len(s.obs[0]) == 4 and len(s.drive) > 20
    assert len(s.log) > 100, 'and now every instruction of that run is known'
    # 2. the EEPROM: stores and loads go through the data memory, which the model must end up with too
    await c.kill()
    with open(f'{os.path.dirname(__file__)}/../fw/eeprom.s') as f: prog = Asm(f.read())
    L = await c.load('eeprom'); await c.wr(2, [3]); m = I2CMaster(c, 30)
    await c.mem_write(0, [0x00030002] * 64); mem = [2, 3] * 64 + [0] * 896
    await c.trace_setup(pins=0x0003, drive=0x0003, fifo=True, mark=True, split=256)
    await c.go(L['ee']); await c.clk(60)
    await m.start(); assert await m.wr(0xA0) == 0; assert await m.wr(7) == 0; assert await m.wr(0x99) == 0; await m.stop()
    await m.start(); assert await m.wr(0xA0) == 0; assert await m.wr(6) == 0
    await m.start(); assert await m.wr(0xA1) == 0; assert [await m.rd(True), await m.rd(False)] == [2, 0x99]; await m.stop()
    await c.clk(200); await c.poll()
    s = Session(prog.words, c.trace, lat=12, od=3, mem=mem, pin_mask=3, drive_mask=3); g = s.run()
    chip = [h for w in await c.mem_read(0, 64) for h in (w & 0xffff, w >> 16)]
    assert g.mem[:128] == chip and chip[7] == 0x99, 'same memory in the model as in the chip'
    assert len(s.drive) >= 8

@cocotb.test()
async def host_read_while_the_trace_is_busy(dut):
    """The memory port serves the trace and the threads before the host, and the host port cannot make its reader
    wait.  While a pin changes in every cycle the trace writes in every cycle and no word reaches the host: the
    port must say so, and the same read must come out right as soon as there is room."""
    c = Chip(dut); await c.start()
    want = [0x12345678 ^ (i * 0x01020408) for i in range(8)]
    await c.mem_write(0, want)
    assert await c.mem_read(0, 8) == want and c.reread == 0
    await c.trace_setup(pins=0x0100, wrap=True, split=256)        # a ring in the upper half that records pin 8
    busy = lambda: c.set_ui(0, c.cyc & 1)
    c.hooks.append(busy); await c.clk(20)                         # from now on pin 8 changes in every cycle
    await c.wr(0x0A, [0, 0]); b = await c.rd(9, 32)
    assert [int.from_bytes(bytes(b[i:i + 4]), 'big') for i in range(0, 32, 4)] != want, 'what it sent meanwhile is not the memory'
    wp0, _, st = await c.trace_state(); assert st & 0x10, 'no word can have arrived, and the port says so'
    async def quiet(): await c.clk(4000); c.hooks.remove(busy)
    t = cocotb.start_soon(quiet())
    assert await c.mem_read(0, 8) == want, 'read again until the flag stays down: the words are right'
    assert c.reread >= 1; await t
    wp1, _, st = await c.trace_state(); assert not st & 0x10 and wp1 != wp0
    assert await c.mem_read(0, 8) == want and (await c.trace_state())[2] & 0x10 == 0
    dut._log.info(f'{c.reread} reads were flagged and done again')

@cocotb.test()
async def quad_spi_flash(dut):
    """Four data lines at once: a fast read (6Bh) from a quad SPI flash model, at 10 MHz (40 Mbit/s): six cycles to the
    clock, and each four bits read three clocks after the edge that asked for them."""
    c = Chip(dut); await c.start(lat=11); L = await c.load('qspi'); R = random.Random(4)
    mem = [R.randrange(256) for _ in range(64)]; st = dict(p=(0, 1), n=0, cmd=0, addr=0); edges = []
    def flash():
        sck, cs, io0 = c.chip >> 4 & 1, c.chip >> 5 & 1, c.bus & 1; p, pcs = st['p']; st['p'] = (sck, cs)
        if cs:
            for k in range(4): c.drive(k, None)
            st.update(n=0, cmd=0, addr=0); return
        if sck and not p:
            if st['n'] < 8: st['cmd'] = st['cmd'] << 1 | io0
            elif st['n'] < 32: st['addr'] = st['addr'] << 1 | io0
            st['n'] += 1
            if st['n'] > 32: edges.append(c.cyc)                              # the dummy clocks and the data
        if p and not sck and st['n'] >= 40 and st['cmd'] == 0x6B:
            k = st['n'] - 40; b = mem[(st['addr'] + k // 2) % 64]; nib = b & 15 if k & 1 else b >> 4
            for i in range(4): c.drive(i, nib >> i & 1)
    c.hooks = [flash]; await c.go(L['qspi']); await c.clk(60)
    await c.send(0, [9, 0, 0, 5]); assert await c.recv(0, 9) == mem[5:14]
    assert len(edges) == 8 + 3 + 2 * 9 and {b - a for a, b in zip(edges, edges[1:])} == {6}, edges    # 10 MHz, without a pause
    await c.clk(100); await c.send(0, [3, 0, 0, 0x3e]); assert await c.recv(0, 3) == [mem[62], mem[63], mem[0]]
    await c.clk(100); await c.send(0, [200, 0, 0, 0x11]); assert await c.recv(0, 200) == [mem[(0x11 + i) % 64] for i in range(200)]
    assert (await c.flags()) & 0xE0 == 0

class Tap:
    """A JTAG TAP as IEEE 1149.1 describes it: 4-bit IR, IDCODE and BYPASS."""
    NEXT = dict(TLR=('RTI', 'TLR'), RTI=('RTI', 'SDS'), SDS=('CDR', 'SIS'), CDR=('SDR', 'E1D'), SDR=('SDR', 'E1D'),
                E1D=('PDR', 'UDR'), PDR=('PDR', 'E2D'), E2D=('SDR', 'UDR'), UDR=('RTI', 'SDS'), SIS=('CIR', 'TLR'),
                CIR=('SIR', 'E1I'), SIR=('SIR', 'E1I'), E1I=('PIR', 'UIR'), PIR=('PIR', 'E2I'), E2I=('SIR', 'UIR'), UIR=('RTI', 'SDS'))
    def __init__(s, idcode): s.id = idcode; s.st = 'TLR'; s.ir = 2; s.sh = 0; s.n = 1; s.tdo = 0
    def rise(s, tms, tdi):
        if s.st == 'CDR': s.sh, s.n = (s.id, 32) if s.ir == 2 else (0, 1)
        elif s.st == 'SDR': s.sh = s.sh >> 1 | tdi << s.n - 1
        elif s.st == 'CIR': s.sh, s.n = 1, 4
        elif s.st == 'SIR': s.sh = s.sh >> 1 | tdi << 3
        elif s.st == 'UIR': s.ir = s.sh
        s.st = s.NEXT[s.st][tms]
        if s.st == 'TLR': s.ir = 2
    def fall(s):
        if s.st in ('SDR', 'SIR'): s.tdo = s.sh & 1

@cocotb.test()
async def jtag_controller(dut):
    """Read the IDCODE of a TAP model, then put it in BYPASS and pass a pattern through."""
    c = Chip(dut); await c.start(lat=16); c.tape = []; L = await c.load('jtag'); tap = Tap(0x4BA00477); p = [0]
    def dev():
        tck = c.chip & 1
        if tck and not p[0]: tap.rise(c.chip >> 1 & 1, c.chip >> 2 & 1)
        if p[0] and not tck: tap.fall()
        p[0] = tck; c.drive(3, tap.tdo)
    c.hooks = [dev]; await c.go(L['jtag']); await c.clk(60)
    async def shift(n, tms, tdi=0):
        await c.send(0, [n, tms, tdi]); return (await c.recv(0, 1))[0] >> 8 - n
    await shift(5, 0x1f)                                    # reset
    await shift(4, 0b0010)                                  # idle, select DR, capture, shift
    v = 0
    for k in range(4): v |= await shift(8, 0x80 if k == 3 else 0) << 8 * k
    assert v == 0x4BA00477 and tap.st == 'E1D'
    await shift(5, 0b00111)                                 # update, select DR, select IR, capture, shift
    await shift(4, 0b1000, 0xf); assert tap.st == 'E1I'      # BYPASS
    await shift(4, 0b0011)                                  # update IR, select DR, capture, shift
    assert tap.ir == 0xf and tap.st == 'SDR'
    assert await shift(8, 0, 0xA5) == (0xA5 << 1 & 0xff)     # the same bits, one clock late
    assert (await c.flags()) & 0xE0 == 0
    got = c.decode([0, 1, 2, 3], 'jtag:tck=0:tms=1:tdi=2:tdo=3', 'jtag')                            # sigrok's JTAG decoder
    assert got is None or [x for x in got if 'TD' in x][:4] == ['DR TDI: 00000000000000000000000000000000 (0x0), 32 bits', 'DR TDO: 01001011101000000000010001110111 (0x4ba00477), 32 bits',
                                                               'IR TDI: 1111 (0xf), 4 bits', 'IR TDO: 0001 (0x1), 4 bits'], got

@cocotb.test()
async def ps2_host(dut):
    """A PS/2 device model clocks bytes in and out; sending cuts off the receiver."""
    c = Chip(dut); await c.start(od=3, lat=12); c.tape = []; L = await c.load('ps2', HOLD=600); H = 40; got = []
    async def clock(v=None):
        if v is not None: c.drive(1, None if v else 0)
        await c.clk(H); c.drive(0, 0); await c.clk(H); c.drive(0, None)
    async def dev_send(b, bad=False):
        par = 1 ^ bin(b).count('1') & 1 ^ bad
        for v in [0] + [b >> i & 1 for i in range(8)] + [par, 1]: await clock(v)
        await c.clk(3 * H)
    async def dev_recv():
        while c.pin(0): await c.clk()                       # the host holds the clock low ...
        while not c.pin(0): await c.clk()                   # ... and lets go, with the data line low
        assert c.pin(1) == 0; v = 0; await c.clk(H)
        for i in range(10):                                 # eight data bits, parity, stop: taken while the clock is low
            c.drive(0, 0); await c.clk(H); c.drive(0, None); await c.clk(H); v |= c.pin(1) << i
        c.drive(1, 0); await clock(); c.drive(1, None); got.append(v)
    await c.go(L['ps2']); await c.clk(60)
    for b in (0xFA, 0x1C, 0x00): await dev_send(b)
    assert await c.recv(0, 3) == [0xFA, 0x1C, 0x00]
    await dev_send(0x55, bad=True); await c.clk(200); assert (await c.flags()) & 0x0f == 1
    t = cocotb.start_soon(dev_recv()); await c.send(0, [0xED]); await t
    assert got[0] & 0xff == 0xED and got[0] >> 8 & 1 == 1 ^ bin(0xED).count('1') & 1 and got[0] >> 9 == 1
    await c.clk(3 * H); await dev_send(0xAB); assert await c.recv(0, 1) == [0xAB]        # and it listens again
    assert (await c.flags()) & 0xE2 == 0

@cocotb.test()
async def loop_delay(dut):
    """fw/loop.s: a program sees its own pin write LAT + 4 cycles after the write's logical time."""
    for lat in (5, 10, 16):
        c = Chip(dut); await c.start(lat=lat); L = await c.load('loop'); await c.go(L['loop']); await c.clk(700); await c.poll()
        assert len(c.qw[0]) == 1 and len(c.qw[1]) == 1 and c.qw[1][0] - c.qw[0][0] == lat + 4, (lat, c.qw[0], c.qw[1])
        assert (await c.flags()) & 0x80 == 0

@cocotb.test()
async def four_more_from_systemverilog(dut):
    """sv/dshot.sv, dmx.sv, lin.sv and i2s.sv on the chip, each read back from its pins by a decoder of tools/devices.py."""
    import devices
    c = Chip(dut); await c.start(lat=16)
    async def record(name, data, cycles, **params):
        await c.kill(); await c.load_sv(name, **params); await c.go(0); await c.clk(60)
        lv = []; c.hooks = [lambda: lv.append(c.uo)]
        await c.send(0, data); await c.clk(cycles); c.hooks = []
        assert (await c.flags()) & 0xE0 == 0, name
        return lv
    bit = lambda lv, k: [x >> k & 1 for x in lv]
    lv = await record('dshot', [0x41, 0x23, 0x00, 0x00, 0x0f, 0xff, 0x08, 0x01], 9000)
    assert devices.dshot_frames(bit(lv, 0)) == [(0x123, True), (0x000, True), (0xfff, True), (0x801, True)], devices.dshot_frames(bit(lv, 0))
    slots = [0, 10, 20, 255, 0x55, 0xaa, 1]
    lv = await record('dmx', [len(slots)] + slots, 6000 + 720 + len(slots) * 2640 + 800)
    assert devices.dmx_packets(bit(lv, 0)) == [(6000, 720, slots, True)], devices.dmx_packets(bit(lv, 0))
    lv = await record('lin', [0x23, 3, 0x11, 0x22, 0xf0], 80 * 313, BIT=313)
    assert devices.lin_frames(bit(lv, 0), 313) == [(0x23, True, [0x11, 0x22, 0xf0], True)], devices.lin_frames(bit(lv, 0), 313)
    lv = await record('lin', [0x10, 2, 0xff, 0xff], 70 * 313, BIT=313)          # the checksum's carry comes round twice
    assert devices.lin_frames(bit(lv, 0), 313) == [(0x10, True, [0xff, 0xff], True)], devices.lin_frames(bit(lv, 0), 313)
    lv = await record('lin', [0x3c, 2, 0xff, 0xff], 70 * 313, BIT=313)          # a diagnostic frame: the identifier is not in the sum
    assert devices.lin_frames(bit(lv, 0), 313) == [(0x3c, True, [0xff, 0xff], True)], devices.lin_frames(bit(lv, 0), 313)
    words = [0x1234, 0xabcd, 0x8001, 0x7ffe, 0x0000, 0xffff]
    lv = await record('i2s', [b for w in words + [0, 0] for b in (w >> 8, w & 255)], 7 * 640)
    got = devices.i2s_samples(bit(lv, 0), bit(lv, 1), bit(lv, 2))
    assert got[:5] == [(1, 0xabcd), (0, 0x8001), (1, 0x7ffe), (0, 0x0000), (1, 0xffff)], got


@cocotb.test()
async def usb_full_speed_device(dut):
    """fw/usb_fs.s: a full-speed USB device, 12 Mbit/s, five cycles to the bit.  The host of tools/usb.py (written from
    the specification) resets it, reads its descriptors, gives it an address and configures it, twice: once with a
    clock 0.25 % fast and once 0.25 % slow, its two lines switching a fraction of a cycle apart.  The host checks sync,
    bit stuffing, PIDs, CRCs, data toggles, the end of every packet, and that every answer starts 2 to 6.5 bit times
    after the end of the packet it answers.  The first host then misbehaves (usb.abuse): tokens for other addresses
    and endpoints, damaged CRCs, other devices' traffic, a missing ACK, a transfer dropped half way, requests the
    device does not know, bytes full of ones in both directions, a bus reset."""
    import usb
    c = Chip(dut); await c.start(lat=16); L = await c.load('usb_fs')
    await c.trace_setup(split=192)                                   # the descriptors live in data memory
    img = usb.image(); await c.mem_write(0, [img[2 * i] | img[2 * i + 1] << 16 for i in range(192)])
    rounds = [(5.0125, 0.4, 2, 0x7f), (4.9875, -0.4, 3, 0x6b)]             # address 0x7f: seven ones in every token, so a stuffed bit
    rr = random.Random(7)                                            # USB_ROUNDS=n: n more hosts, each with its own clock, skew and pauses
    rounds += [(5 + rr.uniform(-0.0125, 0.0125), rr.uniform(-0.8, 0.8), 10 + i, rr.randrange(1, 128)) for i in range(int(os.environ.get('USB_ROUNDS', 0)))]
    for period, skew, seed, addr in rounds:
        await c.kill(); c.drive(0, 1); c.drive(1, 0); await c.clk(30)
        h = usb.Host(period=period, skew=skew, seed=seed); err = []; hostile = (period, addr) == rounds[0][::3] or bool(os.environ.get('USB_ABUSE'))
        def script():
            d = yield from h.enumerate(address=addr)
            return d, ((yield from usb.abuse(h, addr)) if hostile else 0)
        bus = usb.Bus(h, script())
        def wire():
            if err: return
            try: dp, dm = bus.step(c.chip & 1 if c.chipoe & 1 else None, c.chip >> 1 & 1 if c.chipoe & 2 else None)
            except Exception as e: err.append(e); return
            c.drive(0, None if c.chipoe & 1 else dp); c.drive(1, None if c.chipoe & 2 else dm)
        c.hooks = [wire]
        await c.go(L['usb'], frame=2)
        for _ in range(1200):
            if bus.done or err: break
            await c.clk(200)
        await c.clk(400); c.hooks = []                               # the request thread reports 'configured' at its own pace
        assert not err, f'{err[0]}; the last packets: {h.log[-4:]}'
        assert bus.done, f'the host is not done after {c.cyc} cycles; the last packets: {h.log[-4:]}'
        d, tried = bus.result
        assert d['device'] == usb.DEVICE and d['config'] == usb.CONFIG, d
        assert d['strings'] == {1: 'Moirai', 2: 'Protocol emulator'}, d
        assert tried == (14 if hostile else 0), tried
        # and what somebody else's decoder makes of the two wires: sigrok's USB stack, for logic analysers
        import sigrok
        got = sigrok.usb_requests([x[0] for x in h.line], [x[1] for x in h.line]); hx = sigrok.hexs
        s = usb.DESCRIPTORS; cfg = usb.CONFIG
        want = [f'SETUP in: [ 80 06 00 01 00 00 40 00 ][ {hx(usb.DEVICE)} ] : ACK', f'SETUP out: [ 00 05 {addr:02X} 00 00 00 00 00 ][ ] : ACK',
                f'SETUP in: [ 80 06 00 01 00 00 12 00 ][ {hx(usb.DEVICE)} ] : ACK', f'SETUP in: [ 80 06 00 02 00 00 09 00 ][ {hx(cfg[:9])} ] : ACK',
                f'SETUP in: [ 80 06 00 02 00 00 12 00 ][ {hx(cfg)} ] : ACK', f'SETUP in: [ 80 06 00 03 00 00 FF 00 ][ {hx(s[0x300])} ] : ACK',
                f'SETUP in: [ 80 06 01 03 09 04 FF 00 ][ {hx(s[0x301])} ] : ACK', f'SETUP in: [ 80 06 02 03 09 04 FF 00 ][ {hx(s[0x302])} ] : ACK',
                'SETUP out: [ 00 09 01 00 00 00 00 00 ][ ] : ACK']
        if got is None: dut._log.info('sigrok-cli is not installed: the wires were not shown to its USB decoders')
        else: assert got[:9] == want, [x for x in zip(got, want) if x[0] != x[1]][:2] or got[:9]
        fl = await c.flags(); lag = await c.lag()
        assert fl & 0xEF == 1, f'flags {fl:02x}'                    # configured (sig 1), and never late
        assert lag <= 24, lag
        dut._log.info(f'USB full speed: host bit {period} cycles, {len(h.turns)} answers, turn-around {min(h.turns):.2f} to {max(h.turns):.2f} bit times, {h.naks} NAK, largest lag {lag}' + (f', {tried} kinds of misbehaviour survived' if hostile else '') + ('' if got is None else f'; sigrok decoded {len(got)} control transfers'))
        if getattr(c, 'margin', None):
            dut._log.info('  ' + '; '.join(f'{k}: {v[0]} (thread {v[1]}, word {v[2]:#x})' for k, v in c.margin.items()))
            if os.environ.get('MARGIN') == '2':
                for k, v in c.margin.items(): dut._log.info(f'  {k}: ' + ' '.join(f'{th}:{pc:x}@{lg}' for th, pc, lg in v[4]))
            c.margin = {}

@cocotb.test()
async def usb_keyboard(dut):
    """fw/usb_kbd.s: the full-speed USB device with an interrupt endpoint, as a keyboard.  The host of tools/usb.py
    enumerates it, reads its HID report descriptor, sets the idle rate and then asks endpoint 1 for key reports,
    which the board's computer hands the chip one at a time while the host is already asking (NAK until one is
    there, DATA0 and DATA1 in turn, each acknowledged).  What the host has typed at the end is compared with what
    the board sent.  In between the host sets the keyboard's lamps five times (SET_REPORT: a control transfer with
    data from the host; once the byte is damaged on its first try, once it comes two bit times after the SETUP), and
    the board's computer must be handed exactly those five bytes.  Two hosts, one with a fast clock and one with a slow one; the first then misbehaves in the
    fourteen ways of usb.abuse; and sigrok's USB decoders read the same wires."""
    import usb, sigrok
    c = Chip(dut); await c.start(lat=16); L = await c.load('usb_kbd')
    await c.trace_setup(split=192)
    img = usb.image(usb.KBD_DESCRIPTORS); await c.mem_write(0, [img[2 * i] | img[2 * i + 1] << 16 for i in range(192)])
    rounds = [(5.0125, 0.4, 5, 0x2a, 'Moirai', True), (4.9875, -0.4, 6, 0x55, 'spun', False)]
    rr = random.Random(11)                                           # USB_ROUNDS=n: n more hosts, each with its own clock, skew and pauses
    rounds += [(5 + rr.uniform(-0.0125, 0.0125), rr.uniform(-0.8, 0.8), 20 + i, rr.randrange(1, 128), 'cut', False) for i in range(int(os.environ.get('USB_ROUNDS', 0)))]
    for period, skew, seed, addr, text, hostile in rounds:
        reports = usb.key_reports(text); lamps = [1, 3, 0xff, 0, 2][:len(reports) // 2 + 1]
        await c.kill(); c.drive(0, 1); c.drive(1, 0); await c.clk(30)
        h = usb.Host(period=period, skew=skew, seed=seed); err = []
        def script():
            d = yield from h.enumerate(address=addr)
            k = yield from usb.keyboard(h, addr, len(reports), lamps=lamps)
            return d, k, ((yield from usb.abuse(h, addr, other=2, desc=usb.KBD_DESCRIPTORS)) if hostile else 0)
        bus = usb.Bus(h, script())
        def wire():
            if err: return
            try: dp, dm = bus.step(c.chip & 1 if c.chipoe & 1 else None, c.chip >> 1 & 1 if c.chipoe & 2 else None)
            except Exception as e: err.append(e); return
            c.drive(0, None if c.chipoe & 1 else dp); c.drive(1, None if c.chipoe & 2 else dm)
        c.hooks = [wire]
        await c.go(L['usb'], frame=2)
        async def board():                                           # the next report whenever the FIFO has room for it
            for r in reports:
                while (await c.rd(0x1c))[0] < 8: await c.clk(1000)
                await c.send(0, r)
        cocotb.start_soon(board())
        for _ in range(3000):
            if bus.done or err: break
            await c.clk(200)
        await c.clk(400); c.hooks = []
        assert not err, f'{err[0]}; the last packets: {h.log[-4:]}'
        assert bus.done, f'the host is not done after {c.cyc} cycles; the last packets: {h.log[-4:]}'
        d, (rd, got, naks), tried = bus.result
        assert tried == (14 if hostile else 0), tried
        assert d['device'] == usb.KBD_DEVICE and d['config'] == usb.KBD_CONFIG and rd == usb.HID_REPORT, (d, rd)
        assert got == reports and usb.typed(got) == text, got
        assert await c.recv(1, len(lamps)) == lamps; await c.poll(); assert c.q[1] == [], c.q[1]      # the lamps: those bytes and no others
        fl = await c.flags(); lag = await c.lag()
        assert fl & 0xEF == 1, f'flags {fl:02x}'                    # configured, and never late
        assert lag <= 24, lag
        seen = sigrok.usb_requests([x[0] for x in h.line], [x[1] for x in h.line]); hx = sigrok.hexs
        if seen is None: dut._log.info('sigrok-cli is not installed: the wires were not shown to its USB decoders')
        else:
            assert f'SETUP in: [ 81 06 00 22 00 00 3F 00 ][ {hx(usb.HID_REPORT)} ] : ACK' in seen, seen[-16:]
            assert 'SETUP out: [ 21 0A 00 00 00 00 00 00 ][ ] : ACK' in seen, seen[-16:]
            assert [x for x in seen if x.startswith('SETUP out: [ 21 09')] == [f'SETUP out: [ 21 09 00 02 00 00 01 00 ][ {v:02X} ] : ACK' for v in lamps], seen
            ints = [x for x in seen if x.startswith('BULK in')]      # (on the wire an interrupt transfer is a bulk one)
            assert ints[:len(reports)] == [f'BULK in: [ {hx(r)} ] : ACK' for r in reports], ints[:len(reports)]   # (more follow while the host misbehaves)
        dut._log.info(f'USB keyboard: host bit {period} cycles; it typed {usb.typed(got)!r} from {len(got)} reports; endpoint 1 said NAK {naks} times; {len(h.turns)} answers, turn-around {min(h.turns):.2f} to {max(h.turns):.2f} bit times, largest lag {lag}' + (f'; {tried} kinds of misbehaviour survived' if tried else ''))
        if getattr(c, 'margin', None):
            dut._log.info('  ' + '; '.join(f'{k}: {v[0]} (thread {v[1]}, word {v[2]:#x})' for k, v in c.margin.items()))
            if os.environ.get('TRAIL'): dut._log.info('  TRAIL ' + ' | '.join(f"{k.split()[0]} at {v[3]}: " + ' '.join(f'{t}:{pc:x}@{l}' for t, pc, l in v[4]) for k, v in c.margin.items()))
            c.margin = {}

@cocotb.test()
async def decoded_by_sigrok(dut):
    """Thirty-six programs and devices on the chip (tools/zoo.py), each judged by sigrok's decoder for it, which was
    written by others for logic analysers: from a UART to USB Power Delivery, FlexRay and S/PDIF.  Twenty-six are
    compiled from SystemVerilog, ten are assembly.  The decoders check CRCs, parities and checksums themselves."""
    import zoo, sigrok
    c = Chip(dut); await c.start(lat=16); seen = []
    only = os.environ.get('ZOO')                                     # ZOO=dali,cec make: just those
    for e in zoo.ZOO:
        if only and e['name'] not in only.split(','): continue
        await c.kill(); await c.wr(2, [0])
        if e.get('od'): await c.wr(2, [e['od']])
        if e['prog'].startswith('fw:'): pc = (await c.load(e['prog'][3:], **e.get('params', {})))[e['start']]
        else: await c.load_sv(e['prog'][3:], **e.get('params', {})); pc = 0
        hook = e['device'](c) if 'device' in e else None
        if hook: c.hooks.append(hook)
        await c.go(pc); await c.clk(60); c.tape = []                # record from when the program has put its pins at rest
        await c.clk(e.get('wait', 200)); n, gap = e.get('feed', (len(e['host']), 0))
        for i in range(0, len(e['host']), n): await c.send(0, e['host'][i:i + n]); await c.clk(gap)
        for dt, pin, lv in e.get('pads', []): await c.clk(dt); c.drive(pin, lv)
        await c.clk(e['cycles'])
        tape = c.tape; c.tape = None
        if hook: c.hooks.remove(hook); c.ui |= 0x1f
        fl = await c.flags(); assert fl & 0xE0 == 0, f"{e['name']}: flags {fl:02x}"
        if e.get('trim'):                                           # a stream with no idle line: start just before its first edge
            k = e['pins'][0]; tape = tape[next(i for i in range(1, len(tape)) if (tape[i] ^ tape[i - 1]) >> k & 1) - 1:]
        out = sigrok.decode([[x >> k & 1 for x in tape] for k in e['pins']], e['stack'], e['show'], e['rate'])
        if out is None: continue
        err = e['judge'](out); assert not err, f"{e['name']}: {err}"
        seen.append(e['name'])
    assert only or sigrok.decode([[0, 1]], 'uart:rx=0', 'uart') is None or len(seen) == len(zoo.ZOO)
    dut._log.info(f"sigrok agreed on {len(seen)} of {len(zoo.ZOO)}: {' '.join(seen)}" if seen else 'sigrok-cli is not installed: nothing was shown to its decoders')


class SimBoard:
    """What board/board.py is on the demo board, for the simulated chip: the same calls, answered by this
    testbench.  Every call the script makes, and what it got back, is kept in s.log."""
    def __init__(s, c):
        from cocotb.task import resume
        s.c = c; s.log = []
        def blocking(name, coro):
            call = resume(coro)
            def f(*a):
                r = call(*a); s.log.append([name, [list(x) if isinstance(x, (bytes, bytearray, list, tuple)) else x for x in a],
                                            list(r) if isinstance(r, (bytes, bytearray, list, tuple)) else r])
                return r
            return f
        s.blocking = blocking
        for n in ('xfer', 'uo', 'ui', 'uio', 'pulse'): setattr(s, n, blocking(n, getattr(s, '_' + n)))
    async def _xfer(s, data): return bytes(await s.c.xfer(list(data)))
    async def _uo(s): await s.c.clk(2); return s.c.uo
    async def _ui(s, v): s.c.ui = s.c.ui & ~0x1f | v & 0x1f; await s.c.clk(2)
    async def _uio(s, v):
        for k in range(8): s.c.drive(k, None if v is None else v >> k & 1)
        await s.c.clk(2)
    async def _pulse(s, k, level):
        c = s.c; n = 0
        while (c.uo >> k & 1) == level: await c.clk()
        while (c.uo >> k & 1) != level: await c.clk()
        while (c.uo >> k & 1) == level: await c.clk(); n += 1
        return n / 60e6
    def spi(s, sck, mosi, miso, cs):
        c = s.c; c.drive(cs, 1); c.drive(sck, 0); c.drive(mosi, 1)
        async def xfer(tx, n):
            c.drive(cs, 0); await c.clk(20); r = []
            for j, b in enumerate(list(tx) + [0xff] * n):
                v = 0
                for i in range(7, -1, -1):
                    c.drive(mosi, b >> i & 1); await c.clk(8); v = v << 1 | c.pin(miso); c.drive(sck, 1); await c.clk(7); c.drive(sck, 0)
                if j >= len(tx): r.append(v)
            await c.clk(16); c.drive(cs, 1); await c.clk(40); return bytes(r)
        async def close():
            for k in (sck, mosi, cs): c.drive(k, None)
        return type('Spi', (), dict(xfer=staticmethod(s.blocking('spi.xfer', xfer)), close=staticmethod(s.blocking('spi.close', close))))
    def i2c(s, scl, sda):
        assert (scl, sda) == (0, 1); m = I2CMaster(s.c, 30)
        async def scan():
            found = []
            for a in range(0x08, 0x78):
                await m.start()
                if await m.wr(a << 1) == 0: found.append(a)
                await m.stop()
            return found
        async def write(dev, addr, data):
            await m.start(); assert await m.wr(dev << 1) == 0; assert await m.wr(addr) == 0
            for b in data: assert await m.wr(b) == 0
            await m.stop()
        async def read(dev, addr, n):
            await m.start(); assert await m.wr(dev << 1) == 0; assert await m.wr(addr) == 0
            await m.start(); assert await m.wr(dev << 1 | 1) == 0
            r = [await m.rd(i < n - 1) for i in range(n)]; await m.stop(); return bytes(r)
        async def close():
            s.c.drive(0, None); s.c.drive(1, None)
        return type('I2c', (), {k: staticmethod(s.blocking('i2c.' + k, f)) for k, f in dict(scan=scan, write=write, read=read, close=close).items()})

@cocotb.test()
async def bring_up(dut):
    """The files that go on the demo board's computer (board/moirai.py, the driver, and board/bringup.py, the eight
    steps of a first power-on) run here as they are, against this chip: their SPI transfers go to the host port's
    pins, and where the board would look at a pin or be the far end of a bus, this testbench is.  Everything the
    script asked and was told is written to bring_up.json, which test/replay_bringup.py plays back to the same two
    files under MicroPython, the interpreter on the board.

    Then the board is broken on purpose, one pin at a time: each of the 8 pads, 6 outputs and 5 inputs stuck low and
    stuck high.  The step that tries the pins has to fail on every one of the 38, name the right group of pins, and
    leave the step before it passing.  (On RTL only: the chip is the same in all 38, it is the script that is tried.)"""
    import sys, json
    from cocotb.task import bridge
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../board'))
    import moirai, bringup
    c = Chip(dut); await c.start(); b = SimBoard(c); said = []
    out = await bridge(lambda: bringup.run(moirai.Moirai(b.xfer), b, said.append))()
    for line in said: dut._log.info(line)
    assert [x[0] for x in out] == [f.__name__ for f in bringup.STEPS] and all(ok for _, ok, _ in out), said
    with open(os.path.join(os.path.dirname(__file__), 'bring_up.json'), 'w') as f: json.dump(dict(calls=b.log, result=[list(x) for x in out]), f)
    if os.environ.get('GATES') == 'yes': return
    groups = ('pads 0-7', 'outputs 8-13', 'inputs 8-12'); found = 0
    for g, n in enumerate((8, 6, 5)):
        for k in range(n):
            for stuck in (c.low, c.high):
                stuck[g] = 1 << k; b = SimBoard(c)
                out = await bridge(lambda: bringup.run(moirai.Moirai(b.xfer), b, lambda line: None, steps=(bringup.ident, bringup.pins)))()
                stuck[g] = 0
                assert out[0][1] and not out[1][1] and out[1][2].startswith('Fail: ' + groups[g]), (groups[g], k, stuck is c.high, out)
                found += 1
    dut._log.info(f'{found} stuck pins planted, {found} found by the pins step')

@cocotb.test()
async def an_edge_every_clock(dut):
    """What the clock allows, a pin does.  A pulse one cycle long.  A 30 MHz square wave, an edge in every cycle.
    Thirty-two data bits at one to a cycle, 60 Mbit/s, from two registers back to back.  And a stream that does
    not end with the registers: 1024 bits out of the data memory at two cycles to the bit, 30 Mbit/s, the nineteen
    instructions that each sixteen bits cost fitting in their thirty-two cycles.  Nothing late anywhere."""
    R = random.Random(60); mem = [R.getrandbits(32) for _ in range(32)]
    c = Chip(dut); await c.start(lat=12); await c.trace_setup(split=64)            # the trace keeps off the words below 64
    L = await c.load_text('''
.pin P 8
fast:   pin  P=0         #20
        pin  P=1         #1          // one cycle high
        pin  P=0         #9
        setn 16
        pin  P=1         #1
        pin  P=0         #1   loop1  // an edge in every cycle, sixteen times round
        ldi  r0, 0xB38F
        ldi  r1, 0x5A5A
        nop              #8
        setn 16
        out  P, r0       #1   loop0  // a bit in every cycle
        setn 16
        out  P, r1       #1   loop0
        pin  P=0
        ldi  r3, 64
        ldi  r2, 0
        seek r2          #20
mem:    tget r0                      // sixteen bits from the memory,
        setn 16
        out  P, r0       #2   loop0  // two cycles each,
        djnz r3, mem                 // and the next sixteen follow without a gap
        pin  P=0   end
''')
    await c.mem_write(0, mem); c.tape = []
    await c.go(L['fast']); await c.clk(2300)
    t = [x >> 8 & 1 for x in c.tape]; i = t.index(1)
    assert t[i:i + 10] == [1] + [0] * 9, 'a pulse of one cycle'
    assert t[i + 10:i + 42] == [1, 0] * 16, '30 MHz'
    bits = [0xB38F >> k & 1 for k in range(16)] + [0x5A5A >> k & 1 for k in range(16)]
    assert t[i + 42:i + 50] == [0] * 8 and t[i + 50:i + 82] == bits, '32 bits at 60 Mbit/s'
    j = i + 82 + 20; want = [w >> k & 1 for w in mem for k in range(32)]
    assert t[i + 82:j] == [0] * 20 and t[j:j + 2048] == [b for b in want for _ in range(2)] and not any(t[j + 2048:]), '1024 bits at 30 Mbit/s'
    assert await c.flags() == 0 and await c.lag() < 12, (hex(await c.flags()), await c.lag())
