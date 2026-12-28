# SPDX-License-Identifier: Apache-2.0
"""The playground's engine: a program, a description of what is wired to the pins, and out comes every pin
in every cycle.  It runs the project's own tools unchanged (moasm, mosv, golden, svcheck's lag estimate,
devices' CAN monitor), in CPython or in the browser.

What runs the program is the reference model, tools/golden.py: the definition of the chip that the RTL is
compared with, cycle by cycle, in the lockstep test.  It is not the RTL.

The setup is a few lines of text:

    latency 8                    pin latency, 1 to 16
    cycles 4000                  how long to run
    start uart                   a thread at this label (frame 0, cycle 8);  start tx_b frame 1 at 40
    host 0: 0x48 0x69 "text"     bytes waiting in a host channel
    host 0 at 900 every 200: 1 2 3     bytes that arrive later, one every 200 cycles as from a host over SPI
    def BIT 87                   give an .equ of the program another value
    od 0 1 2                     open-drain pins
    tie 0 1 2                    pins on one wire with a pull-up
    link out8 in8                an input pin wired to an output pin
    pin in9: 0=1 300=0 420=1     an outside driver: cycle=level
    uart in8 bit=87 at=200: 0x41 0x42    an outside UART transmitter
    cansend 0 bit=120 at=300: 0x7A5 1 2 3    an outside CAN node that sends one frame (identifier, then data)
    can 0 bit=120                take CAN frames apart on this wire and list them
    mem 0: 0x1234 7              data memory, 16-bit words from this address
    show TX=out8 RX=in8 BUS=0 A=d1    what to draw, top to bottom (d1: only what the chip itself drives on pin 1)
    view 10600 12700             the cycles to show first

Pins: 0 to 7 are the eight two-way pins, in8 to in15 the inputs, out8 to out15 the outputs.
"""
import json, re
import moasm, golden, mosv, svcheck, devices


class SetupError(Exception): pass


def pinref(x):
    """('io', n) | ('in', n) | ('out', n)"""
    m = re.fullmatch(r'(uio|in|i|out|o|d)?(\d+)', x.lower())
    if not m: raise SetupError(f'{x!r} is not a pin: write 0 to 7, in8 to in15 or out8 to out15')
    k, n = m[1], int(m[2])
    if k == 'd' and n < 8: return ('drv', n)
    if k in (None, 'uio'):
        if n > 7: raise SetupError(f'pin {n}: say in{n} or out{n} (only 0 to 7 are two-way)')
        return ('io', n)
    if n < 8 or n > 15: raise SetupError(f'{x}: inputs and outputs are numbered 8 to 15')
    return ('in' if k in ('in', 'i') else 'out', n)


def numbers(text):
    out = []
    for tok in re.findall(r'"[^"]*"|\S+', text):
        if tok.startswith('"'): out += list(tok[1:-1].encode())
        else: out.append(int(tok, 0))
    return out


def parse_setup(text):
    S = dict(lat=8, cycles=2000, start=[], host=[[], [], [], []], host_at=[], defs={}, od=0, ties=[], links=[], drv={}, uarts=[], cansends=[],
             cans=[], mem={}, show=[], view=None)
    for ln, raw in enumerate(text.splitlines(), 1):
        t = raw.split('#')[0].strip() if not re.search(r'"', raw) else raw.strip()
        if not t or t.startswith('//'): continue
        try:
            head, _, rest = t.partition(':'); w = head.split(); k = w[0].lower(); kv = dict(x.split('=') for x in w[1:] if '=' in x)
            if k == 'latency': S['lat'] = int(w[1]); assert 1 <= S['lat'] <= 16, 'latency is 1 to 16'
            elif k == 'cycles': S['cycles'] = int(w[1]); assert 1 <= S['cycles'] <= 1000000, 'cycles: 1 to 1000000'
            elif k == 'start':
                f = int(w[w.index('frame') + 1]) if 'frame' in w else 0; at = int(w[w.index('at') + 1]) if 'at' in w else 8
                S['start'].append((w[1], f, at))
            elif k == 'host':
                if 'at' in w:
                    at = int(w[w.index('at') + 1]); ev = int(w[w.index('every') + 1]) if 'every' in w else 0
                    if ev: S['host_at'] += [(at + i * ev, int(w[1]), [x]) for i, x in enumerate(numbers(rest))]
                    else: S['host_at'].append((at, int(w[1]), numbers(rest)))
                else: S['host'][int(w[1])] += numbers(rest)
            elif k == 'def': S['defs'][w[1]] = int(w[2], 0)
            elif k == 'od':
                for x in w[1:]: S['od'] |= 1 << pinref(x)[1]
            elif k == 'tie': S['ties'].append([pinref(x)[1] for x in w[1:] if pinref(x)[0] == 'io'])   # two-way pins only
            elif k == 'link':
                a, b = pinref(w[1]), pinref(w[-1])
                if a[0] == 'in': a, b = b, a
                assert b[0] == 'in' and a[0] in ('out', 'io'), 'link an output or a two-way pin to an input'
                S['links'].append((a, b[1]))
            elif k == 'pin':
                p = pinref(w[1]); assert p[0] != 'out', 'an output pin cannot be driven from outside'
                S['drv'].setdefault(p, []).extend((int(a), int(b)) for a, b in (x.split('=') for x in rest.split()))
            elif k == 'uart':
                p = pinref(w[1]); assert p[0] != 'out', 'the UART transmitter needs an input or two-way pin'
                S['uarts'].append((p, int(kv['bit']), int(kv.get('at', 0)), numbers(rest)))
            elif k == 'cansend':
                d = numbers(rest); S['cansends'].append((pinref(w[1]), int(kv.get('bit', 120)), int(kv.get('at', 0)), d[0], d[1:]))
            elif k == 'can': S['cans'].append((pinref(w[1]), int(kv.get('bit', 120))))
            elif k == 'mem': S['mem'][int(w[1], 0)] = numbers(rest)
            elif k == 'view': S['view'] = [int(w[1]), int(w[2])]
            elif k == 'show':
                for x in w[1:]:
                    name, _, p = x.rpartition('='); S['show'].append((name or p, pinref(p)))
            else: raise SetupError(f'unknown word {w[0]!r}')
        except SetupError as e: raise SetupError(f'setup line {ln}: {e}') from None
        except (ValueError, IndexError, KeyError, AssertionError) as e: raise SetupError(f'setup line {ln}: {raw.strip()!r}: {e}') from None
    return S


def build(src, lang, defs=None):
    """Assemble, or compile and assemble.  -> dict(words, listing, labels, need, asm, ports, od)"""
    ports, od, asm = [], 0, src
    if lang == 'sv':
        asm, m = mosv.compile_sv(src, defs or None); ports = [(n, d, p) for n, d, p, _ in m['ports']]; od = m.get('od_mask', 0); defs = None
    p = moasm.Asm(asm, defs=defs)
    c = moasm.chains(p.words); k = max(c, key=lambda x: c[x][1])
    return dict(words=p.words, listing=[(pc, w, raw) for pc, w, raw in p.lines], labels=dict(p.labels), need=c[k][1] + 3,
                need_at=k, asm=asm, ports=ports, od=od)


class Rec(svcheck.Watched):
    """The reference model, noting which thread ran what at which instant."""
    def __init__(s, *a, **k): super().__init__(*a, **k); s.act = []
    def step(s, k, T):
        h = s.th[k]; s.act.append((T, k, h.pc, h.f))
        return super().step(k, T)


def rle(seq):
    out = []; last = object()
    for i, v in enumerate(seq):
        if v != last: out.append([i, v]); last = v
    return out


class NodeRtl:
    """The RTL's WebAssembly build, run by node, for use outside a browser (tools/playground/rtl_node.js)."""
    def __init__(s, js, node='node'):
        import os, subprocess
        here = os.path.dirname(os.path.abspath(__file__))
        s.p = subprocess.Popen([node, os.path.join(here, 'rtl_node.js'), os.path.abspath(js)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    def _c(s, *a): s.p.stdin.write(' '.join(map(str, a)) + '\n')
    def reset(s, lat, od): s._c('r', lat, od)
    def word(s, a, w): s._c('w', a, w)
    def mem(s, a, w): s._c('m', a, w)
    def spawn(s, pc, f): s._c('p', pc, f)
    def host(s, ch, b): s._c('h', ch, b)
    def step(s, pads): s._c('s', pads); s.p.stdin.flush(); return int(s.p.stdout.readline())
    def events(s): s._c('e'); s.p.stdin.flush(); return json.loads(s.p.stdout.readline())
    def close(s):
        try: s._c('q'); s.p.stdin.flush()
        except Exception: pass


def run(src, lang, setup, rtl=None):
    """rtl: an object with the functions of tools/playground/rtl.cpp (reset, word, mem, spawn, host, step, events), or None
    to run the reference model alone."""
    try:
        S = parse_setup(setup)
        b = build(src, lang, S['defs'])
    except (SetupError, moasm.AsmError, mosv.SvError) as e:
        return dict(ok=False, error=str(e))
    try: return simulate(b, S, rtl)
    except SetupError as e: return dict(ok=False, error=str(e))
    except golden.Livelock: return dict(ok=False, error='a thread loops without ever letting time pass')


class Wiring:
    """What is connected to the sixteen pads, and what each wire does in each cycle.

    Cycle e is the time between clock edge e and the next.  out[e] is what the chip drives after edge e.  The
    pads in cycle e follow from that and from the drivers outside.  A thread whose logical time is T sees the
    pads of cycle T - 4: a pad is sampled at the next edge, passes two flip-flops (src/project.v) and is filed
    in the history.  So a program reads back its own write LAT + 4 cycles after the write's logical time."""
    def __init__(s, S, od, n):
        s.n = n
        net = list(range(8))
        for t in S['ties']:
            r = min(net[p] for p in t); old = {net[p] for p in t}
            net = [r if x in old else x for x in net]
        s.net = net
        s.pulled = {net[p] for t in S['ties'] for p in t} | {net[p] for p in range(8) if od >> p & 1}
        ext = {}
        for p, ev in S['drv'].items():
            ext.setdefault(p, []).append(svcheck.levels(ev, n, first=sorted(ev)[0][1] if ev else 1))
        for p, bit, at, data in S['uarts']:
            lv = [1] * n; t = at
            for byte in data:
                for v in [0] + [byte >> i & 1 for i in range(8)] + [1]:
                    for c in range(t, min(t + bit, n)): lv[c] = v
                    t += bit
                t += bit                                    # one more bit time of rest between bytes
            ext.setdefault(p, []).append(lv)
        for p, bit, at, ident, data in S['cansends']:
            snd = devices.CanSender(bit); snd.send(devices.can_bits(ident, data), at)
            ext.setdefault(p, []).append([snd(c) for c in range(n)])
        s.ext = ext
        s.link = {}
        for a, q in S['links']: s.link.setdefault(q, []).append(a)
        s.mons = [(p, devices.CanMonitor(bit)) for p, bit in S['cans']]
        s.chip = []; s.words = []
        s.wires = {('io', p): [] for p in range(8)}; s.wires.update({('in', q): [] for q in range(8, 16)})
        s.drive = {p: [] for p in range(8)}
        _, s.w0 = s.resolve(0, 0, 0)

    def resolve(s, T, o, oe):
        """Every pad in cycle T, given what the chip drives: {pin: level}, and the same as one word."""
        net, ext = s.net, s.ext; lv = {}; out = {}; v = 0
        for r in set(net):
            ds = []
            for p in range(8):
                if net[p] != r: continue
                if oe >> p & 1: ds.append(o >> p & 1)
                ds += [x[T] for x in ext.get(('io', p), [])]
            lv[r] = 0 if 0 in ds else 1 if ds else (1 if r in s.pulled else 0)
        for p in range(8): out[('io', p)] = lv[net[p]]; v |= lv[net[p]] << p
        for q in range(8, 16):
            ds = [x[T] for x in ext.get(('in', q), [])]
            for a in s.link.get(q, []): ds.append(lv[net[a[1]]] if a[0] == 'io' else o >> a[1] & 1)
            x = (0 if 0 in ds else 1) if ds else 0
            out[('in', q)] = x; v |= x << q
        return out, v

    def pads(s, e): return s.words[e] if e >= 0 else s.w0          # the pads of cycle e as one word

    def seen(s, T):
        """What a thread with logical time T sees.  The first samples after reset are what the two flip-flops
        of src/project.v are reset to."""
        return 0 if T <= 0 else 0x8000 if T < 3 else s.pads(T - 4)

    def after(s, T, o, oe):
        """The chip's outputs after edge T are known: work out cycle T."""
        s.chip.append((o, oe))
        out, v = s.resolve(T, o, oe); s.words.append(v)
        for k, x in out.items(): s.wires[k].append(x)
        for p in range(8): s.drive[p].append((2 if o >> p & 1 else 1) if oe >> p & 1 else 0)
        for p, m in s.mons: m(T, s.wires[p][T] if p[0] != 'out' else o >> p[1] & 1)


def simulate(b, S, rtl=None):
    n, lat = S['cycles'], S['lat']; words, labels = b['words'], b['labels']
    od = S['od'] | b['od']
    spawns = {}
    for lab, f, at in (S['start'] or [(None, 0, 8)]):
        if lab is not None and lab not in labels: raise SetupError(f'start {lab}: the program has no such label')
        spawns.setdefault(at, []).append((labels[lab] if lab is not None else 0, f))
    mem = [0] * 1024
    for a, ws in S['mem'].items(): mem[a:a + len(ws)] = [x & 0xffff for x in ws]
    arrive = {}
    for at, ch, data in S['host_at']: arrive.setdefault(at, []).append((ch, data))
    W = Wiring(S, od, n)
    check = None

    if rtl is None:
        # the reference model, closed around the wiring
        g = Rec(words, lat=lat, od=od, tx=S['host'], mem=mem)
        cur = [0]; prev = 0
        it = g.run_until(0, n, lambda t: cur[0], spawns)
        for T in range(n):
            cur[0] = W.seen(T); g.changed = cur[0] ^ prev; prev = cur[0]
            for ch, data in arrive.get(T, []):              # bytes from the host wake a thread that waits for them
                g.tx[ch] += data
                for h in g.th:
                    if h.st == golden.POP and h.wp == ch: h.st = golden.RUN; h.t = T
            _, o, oe, vv = next(it); W.after(T, o, oe)
        act = [(T, k, pc, None) for T, k, pc, f in g.act]
        recs = list(g.recs); sigs = list(g.sigs)
        late = (g.maxlag >= lat) or g.lag_read > 15 or g.lag_any >= 31
        lag = dict(exact=False, write=g.maxlag, any=g.lag_any, read=g.lag_read, late=bool(late), late_at=None)
        engine = 'model'
    else:
        # the RTL, closed around the same wiring ...
        rtl.reset(lat, od)
        for a in range(512): rtl.word(a, words[a] if a < len(words) else 0xFE000000)
        for a in range(512): rtl.mem(a, mem[2 * a] | mem[2 * a + 1] << 16)
        for ch in range(4):
            for x in S['host'][ch]: rtl.host(ch, x & 255)
        out = []
        for c in range(n):
            for ch, data in arrive.get(c, []):
                for x in data: rtl.host(ch, x & 255)
            for pc, f in spawns.get(c, []): rtl.spawn(pc, f)
            v = rtl.step(W.pads(c - 1)); out.append(v); W.after(c, v & 0xffff, v >> 16)
        r = rtl.events(); ev = r['ev']
        act = [(t, a >> 17 & 15, a >> 8 & 511, a & 255) for a, t in ev if a >> 28 == 8]
        recs = [(t, a >> 16 & 15, a & 0xffff) for a, t in ev if a >> 28 == 1]
        sigs = [(t, a & 15) for a, t in ev if a >> 28 == 3]
        lag = dict(exact=True, write=r['lagw'], any=r['laga'], read=None, late=bool(r['late']), late_at=r['late'] - 1 if r['late'] else None)
        engine = 'rtl'
        # ... and the reference model, given exactly the pins, the starts and the host bytes the RTL saw
        check = replay(words, lat, od, mem, n, out, ev, r['over'], W.seen, act, recs)

    show = S['show'] or ([(nm, ('io' if p < 8 else 'out' if d == 'output' else 'in', p)) for nm, d, p in b['ports']] if b['ports'] else
                         [(f'out{q}', ('out', q)) for q in range(8, 14) if any(oe >> q & 1 for _, oe in W.chip)] +
                         [(f'pin {p}', ('io', p)) for p in range(8) if any(oe >> p & 1 for _, oe in W.chip) or ('io', p) in W.ext] +
                         [(f'in{q}', ('in', q)) for q in range(8, 16) if ('in', q) in W.ext or q in W.link])
    rows = []
    for name, p in show:
        if p[0] == 'out': rows.append(dict(name=name, pin=f'out{p[1]}', kind='out', lv=rle([o >> p[1] & 1 for o, _ in W.chip])))
        elif p[0] == 'drv': rows.append(dict(name=name, pin=f'pin {p[1]}, what the chip drives', kind='drv', lv=rle(W.drive[p[1]])))
        elif p[0] == 'in': rows.append(dict(name=name, pin=f'in{p[1]}', kind='in', lv=rle(W.wires[p])))
        else: rows.append(dict(name=name, pin=f'pin {p[1]}', kind='io', lv=rle(W.wires[p]), dr=rle(W.drive[p[1]])))
    lab_at = sorted((pc, nm) for nm, pc in labels.items())
    def where(pc):
        best = None
        for a, nm in lab_at:
            if a <= pc: best = (a, nm)
        return f'{best[1]}+{pc - best[0]}' if best and pc != best[0] else best[1] if best else f'{pc:#x}'
    threads = {}
    for T, k, pc, lg in act:                               # one mark for each visit: thread, instant, where it began
        t = threads.setdefault(k, dict(id=k, at=[]))
        if t['at'] and t['at'][-1][0] == T:
            if lg is not None and lg > t['at'][-1][2]: t['at'][-1][2] = lg
        else: t['at'].append([T, where(pc), lg if lg is not None else -1])
    put = [[T, k - 4 if k < 8 else k - 8, v, int(k >= 8)] for T, k, v in recs if 4 <= k < 12]
    return dict(ok=True, engine=engine, n=n, lat=lat, rows=rows, threads=[threads[k] for k in sorted(threads)], put=put,
                sigs=[[T, v] for T, v in sigs], lag=lag, check=check, steps=len(act), need=b['need'], words=len(words),
                listing=[[pc, f'{w:08x}', raw] for pc, w, raw in b['listing']], asm=b['asm'] if b['ports'] else '',
                can=[[list(f) for f in m.frames] for _, m in W.mons], labels=labels, view=S['view'])


def replay(words, lat, od, mem, n, out, ev, over, seen, act, recs):
    """The reference model on what the RTL saw, compared with what the RTL did: every pin in every cycle, every
    instruction (thread, place, logical time) and every record for the host, up to 40 cycles from the end or to
    the instant of the first late instruction.  This is the comparison of tools/lockstep.py."""
    obs = [[(t, a & 0xffff) for a, t in ev if a >> 28 == 1 and (a >> 16 & 15) == 12 + c] for c in range(4)]
    sp = {}
    for a, t in ev:
        if a >> 28 == 2: sp.setdefault(t, []).append((a & 511, a >> 9 & 3))
    end = max(over - lat - 2 if over >= 0 else n - 40, 0)
    g = Rec(words, lat=lat, od=od, det=True, mem=mem, obs=obs)
    res = dict(cycles=end, same=True, what='')
    try:
        for T, o, oe, vv in g.run_until(0, end, seen, sp):
            if out[T] != (oe << 16 | o):
                res.update(same=False, what=f'pins differ at cycle {T}: RTL {out[T]:08x}, model {oe << 16 | o:08x}'); break
    except (RuntimeError, golden.Livelock) as e:
        res.update(same=False, what=f'the model could not follow the RTL: {e}')
    if res['same']:
        a = [(t, k, pc) for t, k, pc, _ in act if t < end]; m = [(T, k, pc) for T, k, pc, f in g.act if T < end]
        if a != m:
            i = next((i for i, (x, y) in enumerate(zip(a, m)) if x != y), min(len(a), len(m)))
            res.update(same=False, what=f'instruction {i}: RTL ran {a[i:i+1]}, model {m[i:i+1]} (time, thread, word)')
        ra = [x for x in recs if x[0] < end]; rm = [x for x in g.recs if x[0] < end]
        if res['same'] and ra != rm: res.update(same=False, what='the records for the host differ')
        res['instructions'] = len(a)
    return res


def run_json(src, lang, setup, rtl=None): return json.dumps(run(src, lang, setup, rtl))
