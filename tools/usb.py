# SPDX-License-Identifier: Apache-2.0
"""A full-speed USB host and its wire, written from the USB 2.0 specification (chapters 7 to 9).

It is the other end of fw/usb_fs.s in the tests: it sends packets with its own clock (which may be off by
the 0.25 % the specification allows, and whose two lines may switch a fraction of a cycle apart), reads what
the device answers from the levels of the two lines, and checks the things a real host or a protocol
analyser would: sync, bit stuffing, PID, CRC, the shape of the end of packet, and how long the device took.

Everything is counted in clock cycles of the chip.  At 60 MHz a full-speed bit is five of them.

    h = Host(period=5.0125)                 # the host's bit, in the chip's cycles
    def script(h):
        yield from h.reset(400)
        dev = yield from h.control_in(0, [0x80, 6, 0, 1, 0, 0, 8, 0], 8)
    bus = Bus(h, script(h))                 # then, each cycle:  dp, dm = bus.step(chip_dp, chip_dm)
"""
import math, random

OUT, IN, SOF, SETUP, DATA0, DATA1, ACK, NAK, STALL = 1, 9, 5, 13, 3, 11, 2, 10, 14
NAMES = {1: 'OUT', 9: 'IN', 5: 'SOF', 13: 'SETUP', 3: 'DATA0', 11: 'DATA1', 2: 'ACK', 10: 'NAK', 14: 'STALL'}
J, K, SE0 = (1, 0), (0, 1), (0, 0)          # (D+, D-) at full speed

class UsbError(AssertionError): pass

def lsb(v, n): return [v >> i & 1 for i in range(n)]

def crc(bits, poly, n):
    """The CRC of the specification, 8.3.5: starts at all ones, is sent inverted, highest bit first."""
    c = (1 << n) - 1
    for b in bits:
        top = c >> (n - 1) & 1
        c = c << 1 & ((1 << n) - 1)
        if b ^ top: c ^= poly
    return [(~c >> i) & 1 for i in range(n - 1, -1, -1)]

def token_bits(pid, addr, ep):
    f = lsb(addr, 7) + lsb(ep, 4)
    return lsb(pid | (pid ^ 15) << 4, 8) + f + crc(f, 0x05, 5)

def sof_bits(frame):
    f = lsb(frame, 11)
    return lsb(SOF | (SOF ^ 15) << 4, 8) + f + crc(f, 0x05, 5)

def data_bits(pid, data):
    f = [b for x in data for b in lsb(x, 8)]
    return lsb(pid | (pid ^ 15) << 4, 8) + f + crc(f, 0x8005, 16)

def hs_bits(pid): return lsb(pid | (pid ^ 15) << 4, 8)

def stuff(bits):
    """A zero after six ones (7.1.9).  The sync pattern's last one counts."""
    out = []; run = 0
    for b in bits:
        out.append(b); run = run + 1 if b else 0
        if run == 6: out.append(0); run = 0
    return out

def symbols(bits):
    """Line states for a packet: sync, the bits in NRZI (a zero is a change), then two bits of SE0 and one of J."""
    lv = 1; out = []
    for b in stuff([0, 0, 0, 0, 0, 0, 0, 1] + bits):
        if not b: lv ^= 1
        out.append(J if lv else K)
    return out + [SE0, SE0, J]

class Packet:
    def __init__(s, pid, data, at, bits, turn=None): s.pid, s.data, s.at, s.bits, s.turn = pid, data, at, bits, turn
    def __repr__(s): return f'<{NAMES.get(s.pid, s.pid)} {bytes(s.data).hex()} at {s.at}>'

def decode(levels, bit=5, where=''):
    """A packet from the device, given (dp, dm) per cycle from its first K.  The device's clock is the chip's,
    so its bit is exactly `bit` cycles; anything else is an error."""
    def err(m): raise UsbError(f'{where}device packet: {m}')
    n = len(levels)
    st = [levels[min(k * bit + bit // 2, n - 1)] for k in range(n // bit)]
    for k in range(n // bit):                              # every bit holds still for all its cycles
        seg = levels[k * bit:(k + 1) * bit]
        if any(x != seg[0] for x in seg): err(f'the lines change inside bit {k}: {seg}')
    if SE0 not in st: err('no end of packet')
    e = st.index(SE0)
    if st[e:e + 3] != [SE0, SE0, J]: err(f'end of packet is {st[e:e + 3]}, not two bits of SE0 and one of J')
    if any(x not in (J, K) for x in st[:e]): err('both lines high')
    lv = 1; bits = []
    for x in st[:e]:
        v = 1 if x == J else 0
        bits.append(1 if v == lv else 0); lv = v
    if bits[:8] != [0, 0, 0, 0, 0, 0, 0, 1]: err(f'sync is {bits[:8]}')
    run = 1; out = []; k = 8
    while k < len(bits):
        b = bits[k]; k += 1
        if run == 6:
            if b: err('seven ones in a row: a stuffed zero is missing')
            run = 0; continue
        out.append(b); run = run + 1 if b else 0
    if run == 6: err('six ones at the very end and no stuffed zero after them')
    if len(out) < 8 or len(out) % 8: err(f'{len(out)} bits after the sync')
    by = [sum(out[i + j] << j for j in range(8)) for i in range(0, len(out), 8)]
    pid = by[0] & 15
    if by[0] >> 4 != pid ^ 15: err(f'PID byte {by[0]:02x} is not a PID and its complement')
    if pid in (DATA0, DATA1):
        if len(by) < 3: err('a data packet without a CRC')
        f = out[8:-16]
        if out[-16:] != crc(f, 0x8005, 16): err(f'wrong CRC16 on {bytes(by[1:-2]).hex()}')
        return pid, by[1:-2], len(bits)
    if pid in (ACK, NAK, STALL):
        if len(by) != 1: err('a handshake with more than a PID')
        return pid, [], len(bits)
    err(f'a device does not send PID {pid}')

class Host:
    """The host's side.  Its methods are generators: each `yield` is one cycle and gives what the host drives
    in it, (dp, dm) or None.  `line` is what the wire did, one (dp, dm, the chip drives) per cycle."""
    def __init__(s, period=5.0, skew=0.0, seed=1, bit=5, gap=(3.0, 7.0)):
        s.T = period; s.skew = skew; s.bit = bit; s.R = random.Random(seed); s.gap = gap
        s.line = []; s.x = 0.0                 # the host's own clock, a real number of the chip's cycles
        s.log = []; s.turns = []; s.addr = 0; s.frame = 0; s.naks = 0
    @property
    def c(s): return len(s.line)

    def idle(s, n):
        for _ in range(int(n)): yield None
    def reset(s, n=600):
        """Bus reset: both lines low.  (The real one lasts 10 ms; the device sees it after 2.5 us.)"""
        for _ in range(n): yield SE0
        yield from s.idle(40)
    def send(s, bits, what=''):
        sy = symbols(bits); s.x = max(s.x, s.c + 1e-9) + s.R.random()      # the host's clock has any phase
        x0 = s.x; end = x0 + len(sy) * s.T
        s.log.append(('host', what, s.c))
        while s.c < x0: yield None
        while s.c < end:
            # the two lines switch `skew` cycles apart, so a sampler may catch both low or both high for a cycle
            kp = math.floor((s.c - x0) / s.T); km = math.floor((s.c - x0 - s.skew) / s.T)
            dp = sy[min(kp, len(sy) - 1)][0]
            dm = sy[min(km, len(sy) - 1)][1] if km >= 0 else 0
            yield (dp, dm)
        s.eop = x0 + (len(sy) - 1) * s.T       # the moment SE0 turned into J
        s.x = end
    def gap_(s):
        """Between two packets of the host: 2 to 7.5 bit times (7.1.18)."""
        yield from s.idle(s.R.uniform(*s.gap) * s.T)
    def receive(s, what='', limit=18):
        """The device's answer, or None when 18 bit times pass without one (the host's timeout)."""
        t0 = s.c
        while s.c - s.eop < limit * s.T:
            if s.line and s.line[-1][:2] != J:
                if not s.line[-1][2]: raise UsbError(f'{what}: the line left idle and nobody drives it')
                break
            yield None
        else: return None
        first = s.c - 1; lv = []
        while True:
            yield None
            dp, dm, drv = s.line[-1]
            lv = [x[:2] for x in s.line[first:]]
            if len(lv) > 3 * s.bit and all(not x[2] for x in s.line[-2:]): break     # released
            if len(lv) > 12000: raise UsbError(f'{what}: the device never stops')
        while lv and not s.line[first + len(lv) - 1][2]: lv.pop()
        if len(lv) % s.bit: raise UsbError(f'{what}: the device drove the line for {len(lv)} cycles, not a whole number of bits')
        pid, data, nb = decode(lv, s.bit, what + ': ')
        turn = (first - s.eop) / s.T
        # 7.1.18.1: a device answers no sooner than 2 bit times after the end of packet and no later than 6.5
        if not 2.0 <= turn <= 6.5 + 1.0 / s.T: raise UsbError(f'{what}: the device answered {turn:.2f} bit times after the end of packet (allowed: 2 to 6.5)')
        s.turns.append(turn)
        p = Packet(pid, data, first, nb, turn); s.log.append(('device', p, first))
        s.x = s.c; s.eop_dev = s.c
        return p

    # ------------------------------------------------------------ transactions
    def sof(s):
        s.frame = s.frame + 1 & 0x7ff
        yield from s.send(sof_bits(s.frame), f'SOF {s.frame}'); yield from s.gap_()
    def setup(s, addr, ep, data):
        yield from s.send(token_bits(SETUP, addr, ep), f'SETUP {addr}.{ep}'); yield from s.gap_()
        yield from s.send(data_bits(DATA0, data), f'DATA0 {bytes(data).hex()}')
        p = yield from s.receive('SETUP')
        yield from s.gap_()
        return p
    def out(s, addr, ep, pid, data):
        yield from s.send(token_bits(OUT, addr, ep), f'OUT {addr}.{ep}'); yield from s.gap_()
        yield from s.send(data_bits(pid, data), f'{NAMES[pid]} {bytes(data).hex()}')
        p = yield from s.receive('OUT')
        yield from s.gap_()
        return p
    def in_(s, addr, ep, ack=True):
        yield from s.send(token_bits(IN, addr, ep), f'IN {addr}.{ep}')
        p = yield from s.receive('IN')
        if p is not None and p.pid in (DATA0, DATA1) and ack:
            # the host's own turn-around: 2 to 7.5 bit times after the device's end of packet
            yield from s.idle(s.R.uniform(2.2, 6.0) * s.T)
            yield from s.send(hs_bits(ACK), 'ACK')
        yield from s.gap_()
        return p

    def control_in(s, addr, req, length, mps=8, tries=400):
        """A control read: SETUP, data stage, status stage.  Returns the bytes, or raises."""
        p = yield from s.setup(addr, 0, req)
        if p is None or p.pid != ACK: raise UsbError(f'SETUP {bytes(req).hex()}: answered {p}')
        data = []; tog = DATA1
        while len(data) < length:
            for _ in range(tries):
                p = yield from s.in_(addr, 0)
                if p is None: raise UsbError('IN: no answer')
                if p.pid != NAK: break
                s.naks += 1; yield from s.idle(20)
            else: raise UsbError('IN: nothing but NAK')
            if p.pid == STALL: return None
            if p.pid != tog: raise UsbError(f'IN: expected {NAMES[tog]}, got {p}')
            tog ^= DATA0 ^ DATA1; data += p.data
            if len(p.data) > mps: raise UsbError(f'IN: {len(p.data)} bytes in a packet, the endpoint takes {mps}')
            if len(p.data) < mps: break
        for _ in range(tries):
            p = yield from s.out(addr, 0, DATA1, [])
            if p is None: raise UsbError('status OUT: no answer')
            if p.pid != NAK: break
            s.naks += 1; yield from s.idle(20)
        if p.pid != ACK: raise UsbError(f'status OUT: answered {p}')
        return data[:length] if len(data) > length else data
    def control_out(s, addr, req, tries=400, data=(), mps=8, damaged=False, hurry=False):
        """A control write: SETUP, the data if there is any (OUT, DATA1 first), then a zero-length IN as status.
        damaged: each data packet goes out once with a wrong CRC16 first, and must not be acknowledged.
        hurry: the data follows the SETUP as soon as the specification allows."""
        tog = DATA1; gap = s.gap
        if hurry: s.gap = (2.0, 2.2)
        p = yield from s.setup(addr, 0, req)
        if p is None or p.pid != ACK: raise UsbError(f'SETUP {bytes(req).hex()}: answered {p}')
        for i in range(0, len(data), mps):
            part = list(data[i:i + mps])
            if damaged:
                bits = data_bits(tog, part); bits[-3] ^= 1
                yield from s.send(token_bits(OUT, addr, 0), f'OUT {addr}.0'); yield from s.gap_()
                yield from s.send(bits, f'{NAMES[tog]} with a wrong CRC16'); p = yield from s.receive('damaged data')
                if p is not None: raise UsbError(f'data with a wrong CRC16 was answered with {p}')
                yield from s.gap_()
            for _ in range(tries):
                p = yield from s.out(addr, 0, tog, part)
                if p is None: raise UsbError('data OUT: no answer')
                if p.pid != NAK: break
                s.naks += 1; yield from s.idle(20)
            if p.pid == STALL: s.gap = gap; return False
            if p.pid != ACK: raise UsbError(f'data OUT: answered {p}')
            tog ^= DATA0 ^ DATA1
        s.gap = gap
        for _ in range(tries):
            p = yield from s.in_(addr, 0)
            if p is None: raise UsbError('status IN: no answer')
            if p.pid != NAK: break
            s.naks += 1; yield from s.idle(20)
        if p.pid == STALL: return False
        if p.pid != DATA1 or p.data: raise UsbError(f'status IN: expected an empty DATA1, got {p}')
        return True

    def enumerate(s, address=5, strings=True):
        """What a host does with a new device (9.1.2, and what Linux and Windows do in practice)."""
        d = {}
        yield from s.reset(); yield from s.sof()
        dev8 = yield from s.control_in(0, [0x80, 6, 0, 1, 0, 0, 64, 0], 64, mps=8)
        d['first'] = dev8; mps = dev8[7] if len(dev8) >= 8 else 8
        yield from s.reset(300); yield from s.sof()
        ok = yield from s.control_out(0, [0x00, 5, address, 0, 0, 0, 0, 0])
        if not ok: raise UsbError('SET_ADDRESS refused')
        yield from s.idle(400 * s.T)                   # the device has 2 ms to take its new address; this is 33 us
        yield from s.sof()
        dev = yield from s.control_in(address, [0x80, 6, 0, 1, 0, 0, 18, 0], 18, mps)
        d['device'] = dev
        c9 = yield from s.control_in(address, [0x80, 6, 0, 2, 0, 0, 9, 0], 9, mps)
        total = c9[2] | c9[3] << 8
        cfg = yield from s.control_in(address, [0x80, 6, 0, 2, 0, 0, total & 255, total >> 8], total, mps)
        d['config'] = cfg
        if strings:
            d['strings'] = {}
            lang = yield from s.control_in(address, [0x80, 6, 0, 3, 0, 0, 255, 0], 255, mps)
            d['langs'] = lang
            for i in sorted({dev[14], dev[15], dev[16]} - {0}):
                sd = yield from s.control_in(address, [0x80, 6, i, 3, lang[2], lang[3], 255, 0], 255, mps)
                d['strings'][i] = bytes(sd[2:]).decode('utf-16-le')
        ok = yield from s.control_out(address, [0x00, 9, cfg[5], 0, 0, 0, 0, 0])
        if not ok: raise UsbError('SET_CONFIGURATION refused')
        s.addr = address
        return d

def abuse(s, address, strings=True, other=1, desc=None):
    """What a device must put up with, after it has an address.  `s` is the Host.  Raises on the first thing
    the device gets wrong; returns the number of things tried."""
    n = 0; desc = desc or DESCRIPTORS; DEVICE = desc[0x0100]          # (other: an endpoint the device does not have)
    def expect(p, pid, what):
        if (p.pid if p else None) != pid: raise UsbError(f'{what}: expected {NAMES.get(pid, "silence")}, got {p}')
    get_dev = [0x80, 6, 0, 1, 0, 0, 18, 0]
    # tokens that are not ours: another address, another endpoint, a damaged CRC5
    for bits, what in ((token_bits(IN, address ^ 1, 0), 'IN to the next address'), (token_bits(IN, address, other), f'IN to endpoint {other}'),
                       (token_bits(IN, address, 0)[:-1] + [1 - token_bits(IN, address, 0)[-1]], 'IN with a wrong CRC5'),
                       (token_bits(IN, 0, 0), 'IN to address 0')):
        if address == 0 and 'address 0' in what: continue
        yield from s.send(bits, what); p = yield from s.receive(what); expect(p, None, what); yield from s.gap_(); n += 1
    # a SETUP whose data is damaged gets no handshake; the same SETUP sent again is taken
    bits = data_bits(DATA0, get_dev); bits[20] ^= 1
    yield from s.send(token_bits(SETUP, address, 0), 'SETUP'); yield from s.gap_()
    yield from s.send(bits, 'DATA0 with a wrong CRC16'); p = yield from s.receive('damaged SETUP'); expect(p, None, 'a SETUP with a wrong CRC16'); yield from s.gap_(); n += 1
    d = yield from s.control_in(address, get_dev, 18)
    if d != DEVICE: raise UsbError(f'device descriptor after a damaged SETUP: {d}')
    # traffic for other devices, data packets included, and a start of frame between every two packets of ours
    for _ in range(3):
        yield from s.sof()
        yield from s.send(token_bits(OUT, address ^ 3, 2), 'OUT to another device'); yield from s.gap_()
        yield from s.send(data_bits(DATA1, [0xff, 0x00, 0xff, 0xfe, 0x7f, 0xff, 0xff, 0xff, 0x01]), 'its data')
        p = yield from s.receive('data for another device'); expect(p, None, 'data for another device'); yield from s.gap_(); n += 1
    # the host does not acknowledge a data packet: the device must send the same one again, same toggle
    p = yield from s.setup(address, 0, get_dev); expect(p, ACK, 'SETUP')
    first = None
    for k in range(400):
        p = yield from s.in_(address, 0, ack=False)
        if p is not None and p.pid != NAK: break
        yield from s.idle(20)
    expect(p, DATA1, 'first IN'); first = p.data
    p = yield from s.in_(address, 0); expect(p, DATA1, 'IN after a missing ACK')
    if p.data != first: raise UsbError(f'after a missing ACK the device sent {p.data}, not {first} again')
    n += 1
    # a new SETUP in the middle of that transfer: the old one is dropped, the new one answered from its start
    d = yield from s.control_in(address, get_dev, 18)
    if d != DEVICE: raise UsbError(f'device descriptor after an abandoned transfer: {d}')
    n += 1
    # a request the device does not know: STALL, until the next SETUP
    p = yield from s.setup(address, 0, [0x80, 0, 0, 0, 0, 0, 2, 0]); expect(p, ACK, 'SETUP of GET_STATUS')
    for k in range(400):
        p = yield from s.in_(address, 0)
        if p is not None and p.pid != NAK: break
        yield from s.idle(20)
    expect(p, STALL, 'IN after an unsupported request')
    p = yield from s.in_(address, 0); expect(p, STALL, 'the next IN')
    d = yield from s.control_in(address, get_dev, 18)
    if d != DEVICE: raise UsbError(f'device descriptor after a STALL: {d}')
    n += 1
    # a descriptor that does not exist: STALL as well
    r = yield from s.control_in(address, [0x80, 6, 9, 3, 0, 0, 255, 0], 255)
    if r is not None: raise UsbError(f'a string that does not exist was answered with {r}')
    n += 1
    # bytes full of ones in both directions: stuffed bits in a request (ignored, but acknowledged) and in an answer
    p = yield from s.setup(address, 0, [0x40, 0xff, 0xff, 0xff, 0xff, 0xff, 0x00, 0x00]); expect(p, ACK, 'a SETUP full of ones')
    if strings:
        d = yield from s.control_in(address, [0x80, 6, 3, 3, 9, 4, 255, 0], 255)
        if d != desc[0x0303]: raise UsbError(f'the descriptor full of ones came back as {d}')
    n += 1
    # a bus reset: the old address is forgotten, address 0 answers
    yield from s.reset(400); yield from s.sof()
    if address:
        yield from s.send(token_bits(IN, address, 0), 'IN to the old address'); p = yield from s.receive('old address'); expect(p, None, 'the old address after a reset'); yield from s.gap_()
    d = yield from s.control_in(0, get_dev, 18)
    if d != DEVICE: raise UsbError(f'device descriptor at address 0 after a reset: {d}')
    return n + 1

class Bus:
    """The two wires: a 1.5 kOhm pull-up on D+ at the device (that is how a full-speed device announces
    itself), 15 kOhm pull-downs at the host.  Whoever drives wins; two drivers at once are an error."""
    def __init__(s, host, script):
        s.h = host; s.g = script; s.done = False; s.result = None; s.clash = 0
    def step(s, chip_dp, chip_dm):
        """One cycle.  chip_dp, chip_dm: 0 or 1 if the chip drives that line, None if not.  Returns the two levels."""
        hd = None
        if not s.done:
            try: hd = next(s.g)
            except StopIteration as e: s.done = True; s.result = e.value
        cd = chip_dp is not None or chip_dm is not None
        if cd and hd is not None:
            raise UsbError(f'cycle {s.h.c}: the host and the device both drive the bus')
        dp = chip_dp if chip_dp is not None else hd[0] if hd is not None else 1
        dm = chip_dm if chip_dm is not None else hd[1] if hd is not None else 0
        s.h.line.append((dp, dm, cd))
        return dp, dm

def run_model(words, labels, script_of, n, lat=16, start='usb', frame=2, mem=None, DP=0, DM=1, nt=14, host=None, stop_when_done=True, tx=None):
    """The reference model closed around the bus.  Returns (host, bus, model, the pads per cycle)."""
    import golden
    h = host or Host(); bus = Bus(h, script_of(h))
    g = golden.Golden(words, lat=lat, mem=mem, nt=nt, tx=tx)
    pads = []; cur = [0]
    it = g.run_until(0, n, lambda t: cur[0], {8: [(labels[start], frame)]})
    for T in range(n):
        cur[0] = 0 if T <= 0 else 0x8000 if T < 3 else pads[T - 4]
        _, o, oe, vv = next(it)
        dp, dm = bus.step(o >> DP & 1 if oe >> DP & 1 else None, o >> DM & 1 if oe >> DM & 1 else None)
        pads.append(dp << DP | dm << DM)
        if bus.done and stop_when_done: break
    return h, bus, g, pads

# ---------------------------------------------------------------- the device's descriptors
def string_desc(text):
    b = text.encode('utf-16-le'); return [len(b) + 2, 3] + list(b)

DEVICE = [18, 1, 0x10, 0x01, 0, 0, 0, 8, 0x09, 0x12, 0x01, 0x00, 0x00, 0x01, 1, 2, 0, 1]      # 1209:0001, pid.codes' test id
CONFIG = [9, 2, 18, 0, 1, 1, 0, 0x80, 50,       # one configuration, bus powered, 100 mA
          9, 4, 0, 0, 0, 0xff, 0, 0, 0]         # one interface, vendor specific, no endpoints but 0
DESCRIPTORS = {0x0100: DEVICE, 0x0200: CONFIG, 0x0300: [4, 3, 0x09, 0x04],
               0x0301: string_desc('Moirai'), 0x0302: string_desc('Protocol emulator'),
               0x0303: [16, 3] + [0xff, 0xff, 0x7f, 0xff, 0xfe, 0xff, 0x3f, 0xfc, 0xff, 0xff, 0xff, 0xff, 0x00, 0xfd]}     # stuffing, every way

# ---------------------------------------------------------------- a keyboard (fw/usb_kbd.s)
HID_REPORT = [0x05, 0x01, 0x09, 0x06, 0xa1, 0x01,                                     # generic desktop, keyboard, application
              0x05, 0x07, 0x19, 0xe0, 0x29, 0xe7, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02,   # eight modifier keys, a bit each
              0x95, 0x01, 0x75, 0x08, 0x81, 0x01,                                     # a reserved byte
              0x95, 0x05, 0x75, 0x01, 0x05, 0x08, 0x19, 0x01, 0x29, 0x05, 0x91, 0x02, 0x95, 0x01, 0x75, 0x03, 0x91, 0x01,   # five lamps
              0x95, 0x06, 0x75, 0x08, 0x15, 0x00, 0x25, 0x65, 0x05, 0x07, 0x19, 0x00, 0x29, 0x65, 0x81, 0x00,   # six keys
              0xc0]                                                                   # the boot keyboard's report, 63 bytes
KBD_DEVICE = [18, 1, 0x10, 0x01, 0, 0, 0, 8, 0x09, 0x12, 0x02, 0x00, 0x00, 0x01, 1, 2, 0, 1]
KBD_CONFIG = [9, 2, 34, 0, 1, 1, 0, 0x80, 50,                       # one configuration, bus powered, 100 mA
              9, 4, 0, 0, 1, 3, 1, 1, 0,                            # one interface: HID, boot, keyboard, one endpoint
              9, 0x21, 0x11, 0x01, 0, 1, 0x22, len(HID_REPORT), 0,  # HID 1.11, one report descriptor
              7, 5, 0x81, 3, 8, 0, 10]                              # endpoint 1 IN, interrupt, 8 bytes, asked every 10 ms
KBD_DESCRIPTORS = {0x0100: KBD_DEVICE, 0x0200: KBD_CONFIG, 0x0300: [4, 3, 0x09, 0x04],
                   0x0301: string_desc('Moirai'), 0x0302: string_desc('Keyboard'), 0x0303: DESCRIPTORS[0x0303], 0x2200: HID_REPORT}
KEYS = {c: 4 + i for i, c in enumerate('abcdefghijklmnopqrstuvwxyz')}

def key_reports(text):
    """What a keyboard reports while `text` is typed: a key down, all keys up, for each letter."""
    out = []
    for ch in text: out += [[2 if ch.isupper() else 0, 0, KEYS[ch.lower()], 0, 0, 0, 0, 0], [0] * 8]
    return out

def typed(reports):
    """And back: the text a host makes of those reports."""
    inv = {v: k for k, v in KEYS.items()}
    return ''.join(inv[r[2]].upper() if r[0] & 0x22 else inv[r[2]] for r in reports if r[2])

def keyboard(s, address, n, tries=4000, lamps=()):
    """What a host does with a keyboard after enumeration: reads the report descriptor, sets the idle rate, and
    then asks endpoint 1 for reports until it has n.  `s` is the Host.  Returns (the descriptor, the reports,
    how often the keyboard said NAK).  lamps: bytes it sends in between, one SET_REPORT each (Num Lock is bit 0,
    Caps Lock bit 1, Scroll Lock bit 2): the first when the idle rate is set, then one after every second report,
    the second of them damaged on its first try and the third hard on the heels of its SETUP."""
    rd = yield from s.control_in(address, [0x81, 6, 0, 0x22, 0, 0, len(HID_REPORT), 0], len(HID_REPORT))
    ok = yield from s.control_out(address, [0x21, 0x0a, 0, 0, 0, 0, 0, 0])
    if not ok: raise UsbError('SET_IDLE refused')
    got = []; tog = DATA0; naks = 0; lamps = list(lamps); sent = 0
    for _ in range(tries):
        if lamps and len(got) >= 2 * sent:
            ok = yield from s.control_out(address, [0x21, 0x09, 0, 2, 0, 0, 1, 0], data=[lamps.pop(0)], damaged=sent == 1, hurry=sent == 2)
            if not ok: raise UsbError('SET_REPORT refused')
            sent += 1; continue
        if len(got) == n: break
        p = yield from s.in_(address, 1)
        if p is None: raise UsbError('IN on endpoint 1: no answer')
        if p.pid == NAK: naks += 1; yield from s.idle(150); continue
        if p.pid != tog: raise UsbError(f'endpoint 1: expected {NAMES[tog]}, got {p}')
        if len(p.data) != 8: raise UsbError(f'endpoint 1: a report of {len(p.data)} bytes')
        tog ^= DATA0 ^ DATA1; got.append(list(p.data))
    else: raise UsbError(f'endpoint 1: {len(got)} of {n} reports after {tries} tries')
    return rd, got, naks

def image(desc=DESCRIPTORS, DIR=16, base=64, tokens=256):
    """Data memory for fw/usb_fs.s, as 16-bit halves: the directory at DIR, the descriptors after it, and at
    `tokens` the sixteen bits that follow the PID of a token to endpoint 0, for each of the 128 addresses."""
    mem = [0] * 1024; a = base; d = DIR
    for adr in range(128): mem[tokens + adr] = sum(x << i for i, x in enumerate(token_bits(IN, adr, 0)[8:]))
    for key, by in desc.items():
        by = list(by) + [0] * (len(by) & 1)
        mem[d:d + 3] = [key, a, len(desc[key])]; d += 3
        for i in range(0, len(by), 2): mem[a] = by[i] | by[i + 1] << 8; a += 1
    mem[d] = 0xffff
    assert d < base and a <= tokens
    return mem
