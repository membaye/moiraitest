#!/usr/bin/env python3
"""Can this program ever be late?  For every input, not for the ones a test happened to try.

    python3 formal/late/late.py                 every case of formal/late/cases.py
    python3 formal/late/late.py uart spi        those
    python3 formal/late/late.py --list
    python3 formal/late/late.py --lemmas free   the one-step facts the search rests on (formal/late/lemmas.py)
    python3 formal/late/late.py --load "uart,BIT=52" --go uart.uart --env free --lat 15 --far 51     a case of your own

How it works.  Yosys turns the kernel's RTL, with an environment around it (top.v, env/), into an
and-inverter graph.  The graph is simulated in three values: 0, 1 and unknown (tern.c).  What a program's
timing depends on is kept known: which thread is where, every thread's time, the pipeline.  Data is unknown:
the host's bytes, the levels of pins nobody constrains, what is in the registers because of them.  From the
reset state the search then visits every state the machine can reach, cycle by cycle, trying both values of
every input the environment leaves open, and checks in each that the late flag stays down.  Since an unknown
stands for both values, one visited state stands for all the states that differ only in data.

There would be no end to it if the clock were part of the state.  It need not be: the kernel only ever uses
differences of times (lemma "shift"), so every state is shifted back to now = 0.  What can no longer matter is
forgotten (lemma "dead"), and a timer that is further off than --far cycles is only known to be far (lemma
"timer"); everything else that is dropped is dropped by calling it unknown, which can only make the search
see more than there is.  When something that decides the timing comes out unknown (a branch on data, a host
byte that is there or not, an edge on a free pin), the search decides it both ways and goes on with both.

Needs Yosys, yosys-abc (for --lemmas), a C compiler, numpy, and Icarus Verilog for the comparison runs.
SPDX-License-Identifier: Apache-2.0
"""
import argparse, collections, ctypes, hashlib, os, re, subprocess, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CORE = os.path.join(ROOT, 'src', 'moirai_core.v')
ALL = np.uint64(0xFFFFFFFFFFFFFFFF)
NT = 14
S_FREE, S_READY, S_TIMER, S_PIN, S_POP, S_JOIN = range(6)

# The nets of the kernel that the search may decide (both ways) when they come out unknown.
NETS = 'taken hfound hk sfound sk looping at_once'.split()
YOSYS = """
read_verilog {top}
read_verilog {env}
read_verilog {core}
prep -top late_top
flatten
expose {nets}
memory_map
opt -fast
setundef -zero -init
setundef -anyseq
techmap
setundef -anyseq
opt -fast
dffunmap
setundef -anyseq
opt_expr
opt_clean
aigmap
opt_clean
write_aiger -ascii -symbols -zinit -vmap {out}.map {out}.aag
"""


def build(env, work):
    """the graph of top.v + env/<env>.v + the kernel, and the simulator; returns the path without extension"""
    os.makedirs(work, exist_ok=True)
    out = os.path.join(work, env); src = [os.path.join(HERE, 'top.v'), os.path.join(HERE, 'env', env + '.v'), CORE, __file__]
    if not os.path.exists(out + '.aag') or os.path.getmtime(out + '.aag') < max(os.path.getmtime(x) for x in src):
        ys = YOSYS.format(top=src[0], env=src[1], core=CORE, out=out, nets=' '.join('w:core.' + n for n in NETS))
        open(out + '.ys', 'w').write(ys)
        r = subprocess.run(['yosys', '-q', '-l', out + '.log', out + '.ys'], capture_output=True, text=True)
        if r.returncode: sys.exit(f'yosys failed, see {out}.log\n' + r.stderr[-2000:])
    so = os.path.join(work, 'tern.so'); c = os.path.join(HERE, 'tern.c')
    if not os.path.exists(so) or os.path.getmtime(so) < os.path.getmtime(c):
        subprocess.run([os.environ.get('CC', 'cc'), '-O2', '-shared', '-fPIC', '-o', so, c], check=True)
    return out


class Aig:
    """The graph as Yosys wrote it: inputs, latches (all starting at 0), outputs, and the ANDs in order."""
    def __init__(s, path, so):
        f = open(path + '.aag'); M, I, L, O, A = map(int, f.readline().split()[1:6])
        s.M, s.I, s.L, s.O, s.A = M, I, L, O, A
        s.in_lit = [int(f.readline()) for _ in range(I)]
        lat = [f.readline().split() for _ in range(L)]
        s.lat_lit = [int(x[0]) for x in lat]; s.lat_next = [int(x[1]) for x in lat]
        assert all(len(x) == 2 or x[2] == '0' for x in lat), 'a latch that does not start at 0'
        s.out_lit = [int(f.readline()) for _ in range(O)]
        ands = np.loadtxt(f, dtype=np.uint32, max_rows=A).reshape(A, 3)
        assert (ands[:, 0] & 1 == 0).all() and (ands[:, 1] < ands[:, 0]).all() and (ands[:, 2] < ands[:, 0]).all()
        assert (np.diff(ands[:, 0].astype(np.int64)) > 0).all()
        s.lhs = np.ascontiguousarray((ands[:, 0] >> 1).astype(np.uint32)); s.r0 = np.ascontiguousarray(ands[:, 1].astype(np.uint32))
        s.r1 = np.ascontiguousarray(ands[:, 2].astype(np.uint32))
        s.inputs = {}; s.outputs = {}; s.latches = {}
        bylit = {l: i for i, l in enumerate(s.lat_lit)}
        for ln in open(path + '.map'):
            p = ln.split()
            if p[0] == 'input': s.inputs[(p[3], int(p[2]))] = s.in_lit[int(p[1])]
            elif p[0] == 'output': s.outputs[(p[3], int(p[2]))] = s.out_lit[int(p[1])]
            elif p[0] == 'wire' and int(p[1]) in bylit and '$' not in p[3]: s.latches[(p[3], int(p[2]))] = bylit[int(p[1])]
        s.lib = ctypes.CDLL(so)
        s.h = np.zeros(M + 1, dtype=np.uint64); s.l = np.zeros(M + 1, dtype=np.uint64)
        s.l[0] = ALL                                              # literal 0 is false
        s.u32p = ctypes.POINTER(ctypes.c_uint32); s.u64p = ctypes.POINTER(ctypes.c_uint64)
        s.args = (ctypes.c_int(A), s.lhs.ctypes.data_as(s.u32p), s.r0.ctypes.data_as(s.u32p), s.r1.ctypes.data_as(s.u32p),
                  s.h.ctypes.data_as(s.u64p), s.l.ctypes.data_as(s.u64p))
        s.in_var = np.array([x >> 1 for x in s.in_lit], dtype=np.int64)
        s.lat_var = np.array([x >> 1 for x in s.lat_lit], dtype=np.int64)
        s.nx_var = np.array([x >> 1 for x in s.lat_next], dtype=np.int64)
        s.nx_inv = np.array([x & 1 for x in s.lat_next], dtype=bool)

    def run(s, forced=()):
        """evaluate every AND from the inputs and latches in s.h, s.l; forced: sorted (node, cases, values)"""
        fv = np.array([x[0] for x in forced], dtype=np.uint32); fm = np.array([x[1] for x in forced], dtype=np.uint64)
        fx = np.array([x[2] for x in forced], dtype=np.uint64)
        s.lib.tern_eval(*s.args, ctypes.c_int(len(forced)), fv.ctypes.data_as(s.u32p), fm.ctypes.data_as(s.u64p), fx.ctypes.data_as(s.u64p))

    def lit(s, lit):
        v = lit >> 1
        return (s.l[v], s.h[v]) if lit & 1 else (s.h[v], s.l[v])


class Layout:
    """The state bits in an order of our own: every register of the RTL in one piece, so a field is a shift
    and a mask on a Python integer.  Yosys names a flip-flop by any wire that is its output; the RTL's own
    register names are the ones used here, and a flip-flop that has none is an error."""
    REGS = set('st pc tm cnt tf fr anc par wm wp rf crc poly run lastb line pinx mp dv dnew dth dpc ir xv xth xpc xt xn xfl xf '
               'hist fut vlow pin_o pin_oe ev_late ev_spin sig max_lag now'.split())

    def __init__(s, aig):
        names = collections.defaultdict(dict)
        for (nm, bit), i in aig.latches.items(): names[nm][bit] = i
        isreg = lambda n: not n.startswith('core.') or re.sub(r'\[\d+\]$', '', n[5:]) in s.REGS
        owner = {}
        for nm in sorted(names, key=lambda n: (not isreg(n), n)):
            for bit, i in names[nm].items(): owner.setdefault(i, (nm, bit))
        assert len(owner) == aig.L, (len(owner), aig.L)
        assert all(isreg(nm) for nm, bit in owner.values()), sorted({nm for nm, bit in owner.values() if not isreg(nm)})
        groups = collections.defaultdict(dict)
        for i, (nm, bit) in owner.items(): groups[nm][bit] = i
        s.field = {}                      # name -> (offset, width in the RTL, {bit of the register: position})
        perm = []
        for nm in sorted(groups):
            g = groups[nm]; off = len(perm); pos = {}
            for bit in sorted(g): pos[bit] = len(perm); perm.append(g[bit])
            s.field[nm] = (off, max(g) + 1, pos)
        s.perm = np.array(perm, dtype=np.int64); s.L = aig.L; s.nbytes = (aig.L + 7) // 8
        s.inv = np.empty(aig.L, dtype=np.int64); s.inv[s.perm] = np.arange(aig.L)
        # Two bits that are always equal are one flip-flop to Yosys (pins 16 to 19 and 20 to 23 in the history are
        # the same four wires), and it belongs to one of them above.  Here every bit finds its flip-flop.
        s.where = {nm: {bit: int(s.inv[i]) for bit, i in bits.items()} for nm, bits in names.items() if isreg(nm)}

    def whole(s, nm):
        off, w, pos = s.field[nm]
        return len(pos) == w and all(pos[b] == off + b for b in range(w))

    def bits(s, x):            # python int -> uint8 array in latch order
        a = np.unpackbits(np.frombuffer(x.to_bytes(s.nbytes, 'little'), dtype=np.uint8), bitorder='little')[:s.L]
        return a[s.inv]

    def pack(s, a):            # uint8 array in latch order -> python int
        return int.from_bytes(np.packbits(a[s.perm], bitorder='little').tobytes(), 'little')


class Field:
    """A register's place in a State.  (Bits that are constants are not in the graph: off and m then cover
    the bits that are, and the value is not the register's value; only whole registers are read as numbers.)"""
    __slots__ = ('off', 'w', 'm', 'M')
    def __init__(s, lay, nm):
        off, w, pos = lay.field[nm]
        s.off, s.w = off, len(pos); s.m = (1 << s.w) - 1; s.M = s.m << s.off


class State:
    """h: the bits that may be 1, l: those that may be 0 (both: unknown); iq: the program memory's output."""
    __slots__ = ('h', 'l', 'iq')
    def __init__(s, h, l, iq): s.h, s.l, s.iq = h, l, iq
    def key(s, n): return hashlib.blake2b(s.h.to_bytes(n, 'little') + s.l.to_bytes(n, 'little') + s.iq.to_bytes(4, 'little'), digest_size=16).digest()
    def get(s, f):
        """the value if every bit is known, else None"""
        a = (s.h >> f.off) & f.m; b = (s.l >> f.off) & f.m
        return a if a ^ b == f.m else None
    def known(s, f): return ((s.h ^ s.l) >> f.off) & f.m == f.m
    def put(s, f, v): s.h = s.h & ~f.M | v << f.off; s.l = s.l & ~f.M | (~v & f.m) << f.off
    def unk(s, f): s.h |= f.M; s.l |= f.M
    def raw(s, f): return (s.h >> f.off) & f.m, (s.l >> f.off) & f.m
    def setraw(s, f, a, b): s.h = s.h & ~f.M | a << f.off; s.l = s.l & ~f.M | b << f.off
    def inside(s, o): return not (s.h & ~o.h) and not (s.l & ~o.l) and s.iq == o.iq


class Late(Exception): pass


class Explorer:
    def __init__(s, aig, rom, lat, entries, par=0, enum=(), rec_k=2, hist=17, far=0, loose=False, gap=64, anyd=(), log=sys.stdout):
        s.a = aig; s.lay = Layout(aig); s.rom = rom; s.log = log; s.lat = lat
        s.hdepth = hist; s.far = far; s.loose = loose; s.anyd = set(anyd); assert far or not anyd
        g = s.f = {nm: Field(s.lay, nm) for nm in s.lay.field}
        per = lambda nm: [g[f'core.{nm}[{i}]'] for i in range(NT)]
        s.st, s.pc, s.tm, s.cnt, s.fr, s.anc, s.par, s.wm, s.wp, s.tf = (per(x) for x in 'st pc tm cnt fr anc par wm wp tf'.split())
        for nm in ['core.now', 'core.xt', 'core.xth', 'core.xpc', 'core.xn', 'core.xf', 'core.dth', 'core.dpc', 'core.ir'] + \
                  [f'core.{x}[{i}]' for i in range(NT) for x in ('st', 'pc', 'tm', 'cnt', 'wm', 'wp')]:
            assert s.lay.whole(nm), nm
        s.fut = [g[f'core.fut[{i}]'] for i in range(16)]
        assert len({tuple(sorted(s.lay.field[f'core.fut[{i}]'][2])) and tuple(b for b in sorted(s.lay.field[f'core.fut[{i}]'][2])) for i in range(16)}) == 1
        s.hist = [g[f'core.hist[{i}]'] for i in range(17)]; s.rf = [g[f'core.rf[{i}]'] for i in range(32)]
        s.engine = [g[f'core.{x}[{i}]'] for i in range(4) for x in ('crc', 'poly', 'run', 'lastb', 'line') if f'core.{x}[{i}]' in g]
        s.outside = [f for nm, f in g.items() if not nm.startswith('core.')]     # the environment's and top.v's own registers
        s.pinx = [g[f'core.pinx[{i}]'] for i in range(4)]
        # what canon() calls unknown, as masks
        s.m_always = sum(f.M for f in s.engine) | sum(s.hist[k].M for k in range(hist + 1, 17)) | (g['core.max_lag'].M if 'core.max_lag' in g else 0)
        s.m_always |= sum(s.rf[r].M for r in s.anyd)                # registers that hold delays of any length
        s.m_free = [sum(f[i].M for f in (s.pc, s.tm, s.cnt, s.fr, s.anc, s.par, s.wm, s.wp, s.tf)) for i in range(NT)]
        s.m_wait = [s.wm[i].M | s.wp[i].M for i in range(NT)]
        # what must be known for a measure of how unknown a state is: everything but data
        s.ctlmask = 0
        for nm, f in g.items():
            if not re.match(r'core\.(rf|crc|poly|run|lastb|line|hist|fut|vlow|tf|xfl|mp|pin_o|pin_oe|sig|max_lag)\b', nm): s.ctlmask |= f.M
        # ---- inputs
        s.const = {}                                   # input -> (h, l), the same in every case
        def setin(nm, val, width):
            for b in range(width):
                if (nm, b) in aig.inputs: s.const[aig.inputs[(nm, b)] >> 1] = (ALL, np.uint64(0)) if val >> b & 1 else (np.uint64(0), ALL)
        setin('lat', lat, 5); setin('par', par, 32); setin('rec_k', rec_k, 4); setin('sp_n', len(entries), 3); setin('sp_gap', gap, 8)
        setin('sp_pc', sum(pc << 9 * i for i, (pc, fr) in enumerate(entries)), 36)
        setin('sp_fr', sum(fr << 2 * i for i, (pc, fr) in enumerate(entries)), 8)
        s.consts = {'par': (par, 32), 'lat': (lat, 5), 'rec_k': (rec_k, 4), 'sp_n': (len(entries), 3), 'sp_gap': (gap, 8),
                    'sp_pc': (sum(pc << 9 * i for i, (pc, fr) in enumerate(entries)), 36), 'sp_fr': (sum(fr << 2 * i for i, (pc, fr) in enumerate(entries)), 8)}
        # inputs that take both values in every cycle: the pins the environment has rules for, the host starting
        # the next thread, the trace memory taking a record
        s.enum_names = [('free', p) for p in enum] + [('sp_go', 0), ('rec_leave', 0)]
        s.enum = [aig.inputs[x] >> 1 for x in s.enum_names]
        assert len(s.enum) <= 6
        s.nlane = 1 << len(s.enum)
        PAT = [0xAAAAAAAAAAAAAAAA, 0xCCCCCCCCCCCCCCCC, 0xF0F0F0F0F0F0F0F0, 0xFF00FF00FF00FF00, 0xFFFF0000FFFF0000, 0xFFFFFFFF00000000]
        s.enumpat = [(np.uint64(PAT[k]), np.uint64(PAT[k] ^ 0xFFFFFFFFFFFFFFFF)) for k in range(len(s.enum))]
        s.iq_var = [aig.inputs[('imem_q', b)] >> 1 for b in range(32)]
        # The history of a pin that is not among those is never remembered: it is unknown, and is decided (both
        # ways) only where and when an instruction or a sleeping thread looks at it.  Pins 16 to 23 are the
        # kernel's own wires; 24 and 26 are made of pins 0 to 3.
        pins = set(enum)
        keep = pins | set(range(16, 24)) | ({24} if {0, 1} <= pins else set()) | ({26} if {2, 3} <= pins else set())
        s.hforget = 0
        for k in range(17):
            for bit, q in s.lay.field[f'core.hist[{k}]'][2].items():
                if bit not in keep: s.hforget |= 1 << q
        # ---- what can be decided when something that must be known comes out unknown
        s.lazy_in = [(nm, aig.inputs[nm] >> 1) for nm in [('tx_ne', 0), ('tx_ne', 1), ('tx_ne', 2), ('tx_ne', 3), ('dm_hit', 0), ('dm_put_free', 0)] if nm in aig.inputs]
        net = lambda nm, w: [aig.outputs.get((nm, b), 0) for b in range(w)]
        s.n_taken = net('core.taken', 1)[0]; s.n_hfound = net('core.hfound', 1)[0]; s.n_hk = net('core.hk', 4)
        s.n_sfound = net('core.sfound', 1)[0]; s.n_sk = net('core.sk', 4); s.n_loop = net('core.looping', 1)[0]
        s.n_once = net('core.at_once', 1)[0]
        s.hall = [s.lay.where[f'core.hist[{k}]'] for k in range(17)]; s.hpos = s.hall[:2]
        s.o_ok = aig.outputs[('ok', 0)]; s.o_en = aig.outputs[('imem_en', 0)]
        s.o_addr = [aig.outputs[('imem_addr', b)] for b in range(9)]
        s.o_cov = [aig.outputs.get(('cov', b), 0) for b in range(8)]
        # ---- what is found on the way
        s.cov = 0; s.pcs = set(); s.nsim = 0; s.nsplit = collections.Counter()
        s.maxlag = 0; s.maxlag_at = None; s.maxw = 0; s.maxw_at = None; s.maxw_key = None; s.seen = None; s.maxd = 0

    # ------------------------------------------------------------------ one cycle
    def sim(s, st, assigns):
        """One cycle from st.  assigns: a list of decisions (dicts); the k-th has cases k*nlane .. (k+1)*nlane-1,
        one for each combination of the inputs that take both values."""
        a = s.a; h, l = a.h, a.l; nl_ = s.nlane
        assert len(assigns) * nl_ <= 64
        h[a.in_var] = ALL; l[a.in_var] = ALL                       # every input unknown ...
        for v, (x, y) in s.const.items(): h[v] = x; l[v] = y       # ... but the numbers of this run,
        for v, (x, y) in zip(s.enum, s.enumpat): h[v] = x; l[v] = y   # the inputs that are tried both ways,
        for b, v in enumerate(s.iq_var):                            # the instruction memory,
            if st.iq >> b & 1: h[v] = ALL; l[v] = 0
            else: h[v] = 0; l[v] = ALL
        sb_h = s.lay.bits(st.h).astype(bool); sb_l = s.lay.bits(st.l).astype(bool)
        h[a.lat_var] = np.where(sb_h, ALL, np.uint64(0)); l[a.lat_var] = np.where(sb_l, ALL, np.uint64(0))
        forced = {}
        for k, assign in enumerate(assigns):                        # and what has been decided, case by case
            if not assign: continue
            M = ((1 << nl_) - 1) << (k * nl_); m = np.uint64(M); nm_ = np.uint64(M ^ 0xFFFFFFFFFFFFFFFF)
            for (kind, x), val in assign.items():
                if kind == 'net':
                    if x >> 1 == 0: continue                        # a net that is a constant
                    val ^= x & 1; x >>= 1
                    if x > a.I + a.L:                               # an AND: decided inside the simulator
                        fm, fv = forced.get(x, (0, 0)); forced[x] = (fm | M, fv | (M if val else 0)); continue
                elif kind == 'sbit': x = int(a.lat_var[s.lay.perm[x]])   # a bit of the state: this half of the state
                h[x] = (h[x] & nm_) | (m if val else np.uint64(0)); l[x] = (l[x] & nm_) | (np.uint64(0) if val else m)
        a.run(sorted((v, np.uint64(fm), np.uint64(fv)) for v, (fm, fv) in forced.items())); s.nsim += 1
        nh = np.where(a.nx_inv, l[a.nx_var], h[a.nx_var]); nl = np.where(a.nx_inv, h[a.nx_var], l[a.nx_var])
        return nh, nl

    def lane_state(s, nh, nl, j, iq):
        one = np.uint64(1); sh = np.uint64(j)
        return State(s.lay.pack(((nh >> sh) & one).astype(np.uint8)), s.lay.pack(((nl >> sh) & one).astype(np.uint8)), iq)

    def unknowns(s, n, far_thread=None):
        """what must be known in a state and is not: a list of names (empty = fine).  far_thread: the thread that
        has just been given a delay of unknown length, which is far by assumption"""
        bad = []; g = s.f; k = n.known
        for nm in ('core.dv', 'core.xv', 'core.now', 'core.ev_late', 'core.ev_spin'):
            if not k(g[nm]): bad.append(nm)
        if not all(k(f) for f in s.outside): bad.append('the surroundings')
        if not all(k(f) for f in s.pinx): bad.append('pinx')
        if bad: return bad
        dv = n.get(g['core.dv']); xv = n.get(g['core.xv'])
        if dv:
            for nm in ('core.dth', 'core.dpc', 'core.dnew'):
                if not k(g[nm]): bad.append(nm)
        if xv or (dv and n.get(g['core.dnew']) == 0):
            for nm in ('core.xth', 'core.xpc', 'core.xt', 'core.xf') + (() if s.loose else ('core.xn',)):
                if not k(g[nm]): bad.append(nm)
        for i in range(NT):
            v = n.get(s.st[i])
            if v is None: bad.append(f'st[{i}]'); continue
            if v == S_FREE: continue
            for f, nm in ((s.pc[i], 'pc'), (s.fr[i], 'fr'), (s.anc[i], 'anc'), (s.par[i], 'par')) + (() if s.loose else ((s.cnt[i], 'cnt'),)):
                if not k(f): bad.append(f'{nm}[{i}]')
            if v in (S_READY, S_TIMER) and not k(s.tm[i]) and not (v == S_TIMER and i == far_thread): bad.append(f'tm[{i}]')
            if v in (S_PIN, S_POP) and not (k(s.wm[i]) and k(s.wp[i])): bad.append(f'wait[{i}]')
        return bad

    def canon(s, n):
        """shift the clock back to zero, and forget what can no longer matter"""
        g = s.f
        d = n.get(g['core.now'])
        if d:                                                       # lemma "shift"
            n.put(g['core.now'], 0)
            for f in s.tm + [g['core.xt']]:
                v = n.get(f)
                if v is None: n.unk(f)
                else: n.put(f, (v - d) & 0xffff)
            raws = [n.raw(f) for f in s.fut]
            for j, f in enumerate(s.fut): n.setraw(f, *raws[(j + d) & 15])
        dv = n.get(g['core.dv']); xv = n.get(g['core.xv'])
        if not dv:                                                  # lemma "dead"
            for nm in ('core.dth', 'core.dpc', 'core.dnew'): n.put(g[nm], 0)
            n.iq = 0
        if not xv:
            n.put(g['core.ir'], 0)
            if not dv or n.get(g['core.dnew']):
                for nm in ('core.xth', 'core.xpc', 'core.xt', 'core.xn', 'core.xf', 'core.xfl'): n.put(g[nm], 0)
        # from here on, only "unknown" is written
        if s.loose:                                                 # loop counters: a loop may end at any turn
            n.unk(g['core.xn'])
            for i in range(NT): n.unk(s.cnt[i])
        n.h |= s.hforget; n.l |= s.hforget                          # pins without rules have no history
        for f in s.rf:                                              # a register with an unknown bit is unknown
            if not n.known(f): n.unk(f)
        n.h |= s.m_always; n.l |= s.m_always                        # CRC, run length, line state: data; history
        for i in range(NT):                                         # older than anyone looks; the statistics
            v = n.get(s.st[i])
            if v == S_FREE: n.h |= s.m_free[i]; n.l |= s.m_free[i]  # a free thread: everything but that it is free
            elif v in (S_READY, S_TIMER, S_JOIN):
                n.h |= s.m_wait[i]; n.l |= s.m_wait[i]              # what it waited for
                if v == S_JOIN: n.unk(s.tm[i])
                elif v == S_TIMER and s.far:                        # a timer far off: all that is kept is that it is far
                    t = n.get(s.tm[i])
                    if t is None or t > s.far: n.unk(s.tm[i])
            else: n.unk(s.tm[i])
        return n

    def candidates(s, st, assign):
        """the things that could be decided in this state, each a list of alternatives that together cover every case"""
        g = s.f; out = []
        xv = st.get(g['core.xv'])
        if xv:
            ir = st.get(g['core.ir']); lag = min((-st.get(g['core.xt'])) & 0xffff, 31)
            am = 0 if ir >> 28 == 5 else ir >> 25 & 7; aa = ir >> 18 & 127
            pinx = st.get(s.pinx[st.get(g['core.xf'])])
            def lvl(k, pin):                                                # the pin k cycles ago: 0, 1 or None
                p = s.hall[k].get(pin)
                if p is None: return None                                   # not in the graph: nothing is said of it
                a, b = st.h >> p & 1, st.l >> p & 1
                return None if a and b else a
            def may(k, pin, mode):                                          # 0 no, 1 yes, None perhaps: the awaited thing at k
                c = lvl(k, pin)
                if mode in (5, 6): return None if c is None else int(c == (mode == 5))
                v = lvl(k + 1, pin)
                if mode == 2: return 0 if c == 0 or v == 1 else 1 if (c == 1 and v == 0) else None
                if mode == 3: return 0 if c == 1 or v == 0 else 1 if (c == 0 and v == 1) else None
                return None if c is None or v is None else int(c != v)
            if 2 <= am <= 6 and ('net', s.n_hfound) not in assign:          # a wait: what the look back finds
                # hist_blk: the earliest k cycles ago that fits, k < lag for an edge, k <= lag for a level.  Only
                # answers that what is known of the history allows are tried.
                top = min(lag - 1 if am <= 4 else lag, 15); pin = (aa & 31) ^ pinx
                fits = [may(k, pin, am) for k in range(top + 1)]
                alts = []
                if 1 not in fits: alts.append({('net', s.n_hfound): 0, **{('net', x): 0 for x in s.n_hk}})
                for k in range(top + 1):
                    if fits[k] != 0 and 1 not in fits[k + 1:]:
                        alts.append({('net', s.n_hfound): 1, **{('net', x): k >> b & 1 for b, x in enumerate(s.n_hk)}})
                out.append(('edge', alts))
            if am == 1 and aa >> 6 & 1 and ('net', s.n_sfound) not in assign:  # a delay that follows the line:
                # the latest change of the instruction's pin at lag or more cycles ago
                op = ir >> 28; pin = ((ir >> 11 & 31) if op in (1, 2, 11, 12, 13, 14) else (ir >> 9 & 31) if op == 3 else ir & 31) ^ pinx
                lo = min(lag, 16); fits = {k: may(k, pin, 4) for k in range(lo, 16)}
                alts = []
                if 1 not in fits.values(): alts.append({('net', s.n_sfound): 0, **{('net', x): 0 for x in s.n_sk}})
                for k in range(lo, 16):
                    if fits[k] != 0 and not any(fits[j] == 1 for j in range(lo, k)):
                        alts.append({('net', s.n_sfound): 1, **{('net', x): k >> b & 1 for b, x in enumerate(s.n_sk)}})
                out.append(('sync', alts))
            if am == 1 and not aa >> 6 & 1 and ('net', s.n_once) not in assign:
                # A delay from a register of unknown content.  What is assumed of such a register is that every
                # delay taken from it is longer than far + 31 cycles: longer than any lag, so the thread sleeps,
                # and far off when it is set.  One alternative, not two: this is the assumption, not a case.
                r = aa & 15; r = (r & 7) if r & 8 else (st.get(g['core.xf']) << 3 | r)
                if r in s.anyd: out.append(('delay', [{('net', s.n_once): 0}]))
        for i in range(NT):                                                 # a thread asleep on a pin: is this the cycle
            if st.get(s.st[i]) == S_PIN:
                wp = st.get(s.wp[i])
                ps = [p for p in (s.hpos[k].get(wp) for k in (0, 1))
                      if p is not None and st.h >> p & 1 and st.l >> p & 1 and ('sbit', p) not in assign]
                if ps:                                                      # the pin now and a cycle ago, together
                    out.append(('pin', [{('sbit', p): v >> b & 1 for b, p in enumerate(ps)} for v in range(1 << len(ps))]))
        for nm, v in s.lazy_in:
            if ('in', v) not in assign: out.append((nm[0], [{('in', v): 0}, {('in', v): 1}]))
        if xv:                                                              # a counted loop; a branch
            op = ir >> 28
            if op in (0, 1, 2, 11, 12, 13, 14) and ir >> 16 & 3 and ('net', s.n_loop) not in assign:
                out.append(('loop', [{('net', s.n_loop): 0}, {('net', s.n_loop): 1}]))
            if op == 3 and ('net', s.n_taken) not in assign:
                out.append(('taken', [{('net', s.n_taken): 0}, {('net', s.n_taken): 1}]))
        return out

    def classify(s, st, assigns):
        """one simulated cycle for each decision in assigns: [(what is unknown and must not be, [(case, next state)],
        a measure of the unknown, the environment's tightest cases)]"""
        out = []
        for c0 in range(0, len(assigns), 64 // s.nlane):
            chunk = assigns[c0:c0 + 64 // s.nlane]
            nh, nl = s.sim(st, chunk)
            en_h, en_l = (int(x) for x in s.a.lit(s.o_en)); ok_h, ok_l = (int(x) for x in s.a.lit(s.o_ok))
            adw = [(int(x), int(y)) for x, y in (s.a.lit(x) for x in s.o_addr)]
            cvw = [(int(x), int(y)) for x, y in (s.a.lit(x) for x in s.o_cov)]
            for k in range(len(chunk)):
                need = None; lanes = []; t = 0; cv = 0
                far_thread = st.get(s.f['core.xth']) if ('net', s.n_once) in chunk[k] else None
                for j0 in range(s.nlane):
                    j = k * s.nlane + j0
                    if not ok_h >> j & 1: continue                  # the surroundings do not do this
                    if ok_l >> j & 1: need = need or ['ok']; t += 1000; continue
                    eh = en_h >> j & 1; el = en_l >> j & 1
                    if eh and el: need = need or ['imem_en']; t += 1000; continue
                    iq = st.iq
                    if eh:
                        if any((x >> j & 1) == (y >> j & 1) for x, y in adw): need = need or ['imem_addr']; t += 100; iq = 0
                        else: iq = s.rom[sum((x >> j & 1) << b for b, (x, y) in enumerate(adw))]
                    n = s.lane_state(nh, nl, j, iq)
                    bad = s.unknowns(n, far_thread)
                    if bad: need = need or bad; t += bin(n.h & n.l & s.ctlmask).count('1')
                    elif not need:
                        lanes.append((j0, n))
                        for b, (x, y) in enumerate(cvw):
                            if x >> j & 1 and not y >> j & 1: cv |= 1 << b
                out.append((need, lanes, t, cv))
        return out

    def expand(s, st):
        """every state that can follow st, as (state, what was chosen)"""
        g = s.f; res = []
        # Timers that are far off do not go off in this cycle, whatever their exact time (lemma "timer"); after it
        # each is either still far or exactly at the limit.
        fars = [i for i in range(NT) if st.get(s.st[i]) == S_TIMER and not st.known(s.tm[i])]
        base = st
        if fars:
            base = State(st.h, st.l, st.iq)
            dv = st.get(g['core.dv']); xlive = st.get(g['core.xv']) or (dv and not st.get(g['core.dnew']))
            for i in fars:
                assert not (dv and st.get(g['core.dth']) == i) and not (xlive and st.get(g['core.xth']) == i)
                base.put(s.tm[i], s.far + 2)
        # What an instruction takes from a pin is data, even where the search knows the pin: the register it
        # goes to and the flag it leaves are unknown from here on.  (A branch on a pin still sees the pin.)
        pinreg = None
        if st.get(g['core.xv']):
            ir = st.get(g['core.ir']); op = ir >> 28
            if op in (2, 12) or (op == 14 and ir >> 5 & 1):
                r = ir >> 7 & 15; pinreg = (r & 7) if r & 8 else (st.get(g['core.xf']) << 3 | r), st.get(g['core.xth'])
        fresh_d = st.get(g['core.dv']) and st.get(g['core.dnew'])       # D holds a thread that was just picked
        def emit(assign, lanes, cv):
            s.cov |= cv
            for j, n in lanes:
                if n.get(g['core.ev_late']) or n.get(g['core.ev_spin']):
                    raise Late(('late' if n.get(g['core.ev_late']) else 'spin', st, assign, j))
                if pinreg:
                    n.unk(s.rf[pinreg[0]])
                    # the flag is in X if X now holds this thread's next instruction (or waits for it), else with the thread
                    fresh = fresh_d and n.get(g['core.xv'])
                    on = not fresh and (n.get(g['core.xv']) or (n.get(g['core.dv']) and not n.get(g['core.dnew'])))
                    n.unk(g['core.xfl'] if on else s.tf[pinreg[1]])
                n = s.canon(n)
                still = [i for i in fars if n.get(s.st[i]) == S_TIMER and not n.known(s.tm[i])]
                for sub in range(1 << len(still)):
                    m = n
                    if sub:
                        m = State(n.h, n.l, n.iq)
                        for b, i in enumerate(still):
                            if sub >> b & 1: m.put(s.tm[i], s.far)
                    res.append((m, (j, len(assign), sub)))
        work = [dict()]
        while work:
            assign = work.pop()
            need, lanes, t, cv = s.classify(base, [assign])[0]
            if not need: emit(assign, lanes, cv); continue
            cands = s.candidates(base, assign)                      # decide one more thing: the first that helps
            flat = [(ci, {**assign, **alt}) for ci, (name, alts) in enumerate(cands) for alt in alts]
            tried = s.classify(base, [x for _, x in flat])
            for ci, (name, alts) in enumerate(cands):
                mine = [(x, r) for (c, x), r in zip(flat, tried) if c == ci]
                if min(r[2] for x, r in mine) < t:
                    s.nsplit[name] += 1
                    for x, r in mine:
                        if r[0]: work.append(x)
                        else: emit(x, r[1], r[3])
                    break
            else:
                raise Late(('unknown', st, assign, need))
        return res

    # ------------------------------------------------------------------ all of them
    def start(s):
        return s.canon(State(0, (1 << s.lay.L) - 1, 0))             # every register at zero: the reset state

    def visit(s, st):
        """what the lemmas ask of a state, what there is to note about it, and the states after it"""
        g = s.f
        if st.get(g['core.dth']) >= NT or st.get(g['core.xth']) >= NT: raise Late(('thread number', st, {}, 0))
        if st.get(g['core.xv']):
            ir = st.get(g['core.ir']); op = ir >> 28; lag = (-st.get(g['core.xt'])) & 0xffff; pc = st.get(g['core.xpc'])
            if op == 4 and ir >> 14 & 15 == 8: raise Late(('clock', st, {}, 0))
            s.pcs.add(pc)
            if lag > s.maxlag: s.maxlag = lag; s.maxlag_at = pc
            if s.anyd and (0 if op == 5 else ir >> 25 & 7) == 1 and not ir >> 24 & 1:     # a delay from a register
                r = ir >> 18 & 15; r = (r & 7) if r & 8 else (st.get(g['core.xf']) << 3 | r)
                if r in s.anyd and lag > s.maxd: s.maxd = lag
            if op in (1, 11, 13) or (op == 14 and not ir >> 5 & 1) or (op == 0 and not (ir >> 5 & 3 == 3 and ir >> 12 & 3 == 3)):
                if lag > s.maxw: s.maxw = lag; s.maxw_at = pc; s.maxw_key = st.key(s.lay.nbytes)
        return s.expand(st)

    def notes(s, other=None):
        """what was noted on the way: handed over by a helper process (and begun afresh there), or taken in from one"""
        if other is None:
            r = (s.cov, s.pcs, s.nsim, s.nsplit, s.maxlag, s.maxlag_at, s.maxw, s.maxw_at, s.maxw_key, s.maxd)
            s.cov = 0; s.pcs = set(); s.nsim = 0; s.nsplit = collections.Counter(); return r
        cov, pcs, nsim, nsplit, maxlag, maxlag_at, maxw, maxw_at, maxw_key, maxd = other
        s.cov |= cov; s.pcs |= pcs; s.nsim += nsim; s.nsplit.update(nsplit); s.maxd = max(s.maxd, maxd)
        if maxlag > s.maxlag: s.maxlag, s.maxlag_at = maxlag, maxlag_at
        if maxw > s.maxw: s.maxw, s.maxw_at, s.maxw_key = maxw, maxw_at, maxw_key

    def explore(s, limit=None, every=50000, jobs=1):
        """Breadth first from the reset state.  With jobs > 1 the states of a depth are shared out among that
        many processes; which states are visited does not depend on it."""
        global _EX
        nb = s.lay.nbytes
        s0 = s.start(); seen = {s0.key(nb): None}; frontier = [s0]; depth = 0; t0 = time.time(); nstate = 1
        pool = None
        if jobs > 1:
            import multiprocessing
            _EX = s; pool = multiprocessing.get_context('fork').Pool(jobs)
        try:
            while frontier:
                nxt = []
                if pool and len(frontier) >= 8 * jobs:
                    n_ = max(8, min(256, len(frontier) // (4 * jobs)))
                    parts = [[(x.h, x.l, x.iq) for x in frontier[i:i + n_]] for i in range(0, len(frontier), n_)]
                    results = pool.imap(_chunk, parts)
                else:
                    results = (_chunk([(x.h, x.l, x.iq)], s) for x in frontier)
                for kind, body, notes in results:
                    if pool and notes: s.notes(notes)
                    if kind == 'late':
                        what, (h, l, iq), assign, extra = body
                        st = State(h, l, iq); s.seen = seen
                        raise Late((what, st, assign, extra), st.key(nb), depth, nstate)
                    for kst, succ in body:
                        for h, l, iq, k, how in succ:
                            if k in seen: continue
                            seen[k] = (kst, how); nxt.append(State(h, l, iq)); nstate += 1
                            if nstate % every == 0:
                                print(f'    {nstate} states, {depth} cycles deep, {time.time() - t0:.0f} s', file=s.log, flush=True)
                            if limit and nstate >= limit: s.seen = seen; return nstate, depth, False
                frontier = nxt; depth += 1
        finally:
            if pool: pool.terminate()
        s.seen = seen
        return nstate, depth, True

    def walk(s, k):
        """the way to the state with key k, walked again so that the states can be shown"""
        path = []; nb = s.lay.nbytes
        while s.seen[k] is not None: path.append(k); k = s.seen[k][0]
        path.reverse(); cur = s.start(); states = [cur]
        for k in path:
            cur = next(n for n, how in s.expand(cur) if n.key(nb) == k); states.append(cur)
        return states

    def show(s, st):
        g = s.f; o = []
        for i in range(NT):
            v = st.get(s.st[i])
            if v == S_FREE: continue
            tm = st.get(s.tm[i])
            what = '?' if v is None else ('ready', 'ready', 'timer', 'pin', 'pop', 'join')[v]
            when = '' if tm is None else f' {tm} to go' if tm < 0x8000 else f' {0x10000 - tm} ago'
            o.append(f"thread {i} {what}{when} at {st.get(s.pc[i]):#05x}")
        d = f"; D: thread {st.get(g['core.dth'])} at {st.get(g['core.dpc']):#05x}" if st.get(g['core.dv']) else ''
        x = f"; X: thread {st.get(g['core.xth'])} at {st.get(g['core.xpc']):#05x}, lag {(-st.get(g['core.xt'])) & 0xffff}" if st.get(g['core.xv']) else ''
        return '; '.join(o) + d + x


_EX = None
def _chunk(states, ex=None):
    """visit some states: ('ok', [(key, [(h, l, iq, key, how)])], notes) or ('late', ...).  In a helper process ex
    is the explorer the process was forked with."""
    own = ex is None; ex = ex or _EX; nb = ex.lay.nbytes; out = []
    for h, l, iq in states:
        st = State(h, l, iq)
        try: succ = ex.visit(st)
        except Late as e:
            what, st2, assign, extra = e.args[0]
            return 'late', (what, (st.h, st.l, st.iq), assign, extra), (ex.notes() if own else None)
        out.append((st.key(nb), [(n.h, n.l, n.iq, n.key(nb), how) for n, how in succ]))
    return 'ok', out, (ex.notes() if own else None)


def assemble(load):
    """'name[@address][,NAME=value...]+...' -> the program memory, the labels as name.label, the words used"""
    sys.path.insert(0, os.path.join(ROOT, 'tools')); import moasm
    rom = [0] * 512; labels = {}; used = set()
    for spec in load.split('+'):
        parts = spec.split(','); nm, _, at = parts[0].partition('@'); at = int(at or '0', 0)
        defs = {k: int(v, 0) for k, v in (x.split('=') for x in parts[1:])}
        p = moasm.Asm(open(os.path.join(ROOT, 'fw', nm + '.s')).read(), origin=at, defs=defs)
        for i, w in enumerate(p.words): assert at + i not in used, 'programs overlap'; rom[at + i] = w; used.add(at + i)
        labels.update({f'{nm}.{k}': v for k, v in p.labels.items()})
    return rom, labels, used


def run_case(c, work, sim=None, jobs=1, log=sys.stdout):
    """one case; returns (as expected?, a dict of what was found)"""
    t0 = time.time()
    g = build(c['env'], work)
    aig = Aig(g, os.path.join(work, 'tern.so'))
    rom, labels, used = assemble(c['load'])
    entries = [(labels[e.split(':')[0]], int(e.split(':')[1]) if ':' in e else 0) for e in c['go'].split(',')]
    ex = Explorer(aig, rom, c['lat'], entries, par=c.get('par', 0), enum=c.get('enum', ()), rec_k=c.get('rec_k', 2),
                  hist=c.get('hist', 17), far=c.get('far', 0), loose=c.get('loose', False), gap=c.get('gap', 64), anyd=c.get('anyd', ()), log=log)
    r = dict(name=c['name'], lat=c['lat'], words=len(used))
    print(f"{c['name']}: {c.get('what', '')}", file=log, flush=True)
    try:
        n, depth, done = ex.explore(limit=c.get('limit'), jobs=jobs)
    except Late as e:
        (what, st, assign, extra), kst, depth, n = e.args
        r.update(verdict='late' if what == 'late' else what, states=n, depth=depth, seconds=time.time() - t0)
        msg = {'late': 'CAN BE LATE', 'spin': 'CAN RUN OUT OF THREADS', 'unknown': f'NOT DECIDED: {extra} came out unknown and nothing that can be decided helps',
               'clock': 'NOT DECIDED: the program copies the time into a register', 'thread number': 'NOT DECIDED: a thread number past the last thread'}[what]
        print(f"  {msg}, {depth + 1} cycles from reset ({n} states visited, {r['seconds']:.0f} s).  The way there:", file=log)
        states = ex.walk(kst)
        for i, x in enumerate(states[-c.get('show', 16):]): print(f'    {len(states) - min(c.get("show", 16), len(states)) + i:5d}  {ex.show(x)}', file=log)
        print(f'    then the late flag', file=log) if what == 'late' else None
        return r['verdict'] == c.get('expect', 'proved'), r
    r.update(verdict='proved' if done else 'stopped', states=n, depth=depth, sims=ex.nsim, maxlag=ex.maxlag, maxw=ex.maxw,
             pcs=len(ex.pcs), cov=ex.cov, seconds=time.time() - t0)
    never = sorted(used - ex.pcs)
    print(f"  {'NEVER LATE' if done else 'stopped at the limit'} at latency {c['lat']}: {n:,} states, the last one {depth} cycles from reset, "
          f"{ex.nsim:,} cycles simulated, {r['seconds']:.0f} s", file=log)
    print(f"  the latest pin write runs at lag {ex.maxw} (at {ex.maxw_at:#05x}), so latency {ex.maxw + 1} is the least; "
          f"the largest lag of any instruction is {ex.maxlag} (at {ex.maxlag_at:#05x})" if ex.maxw_at is not None else
          f"  no pin write; the largest lag of any instruction is {ex.maxlag}", file=log)
    if ex.anyd:
        r.update(delay_from=ex.far + ex.maxd + 1)
        print(f"  for every content of register{'s' if len(ex.anyd) > 1 else ''} {', '.join(str(x) for x in sorted(ex.anyd))} that makes each delay taken from it "
              f"{ex.far + ex.maxd + 1} cycles or longer (the limit for far, {ex.far}, and the largest lag at such a delay, {ex.maxd})", file=log)
    print(f"  instructions executed: {len(ex.pcs)} of {len(used)}" + (f" (never: {', '.join(f'{x:#05x}' for x in never)})" if never else '') +
          (f"; the environment's tightest cases seen: {bin(ex.cov).count('1')} of {c['covers']}" if c.get('covers') else '') +
          (f"; decided on the way: {', '.join(f'{k} {v}' for k, v in sorted(ex.nsplit.items()))}" if ex.nsplit else ''), file=log)
    ok = done and c.get('expect', 'proved') == 'proved' and (not c.get('covers') or bin(ex.cov).count('1') == c['covers']) and \
        (len(never) <= len(c.get('never', ()))) and c.get('delay_from', r.get('delay_from')) == r.get('delay_from')
    if c.get('worst') and ex.maxw_key:
        states = ex.walk(ex.maxw_key)
        print(f'  the way to the latest pin write:', file=log)
        for i, x in enumerate(states[-c['worst']:]): print(f'    {len(states) - min(c["worst"], len(states)) + i:5d}  {ex.show(x)}', file=log)
    cycles = c.get('sim', 0) if sim is None else sim
    if cycles and done:
        import simcheck
        ml = 0; pcs = set(); runs = c.get('sim_runs', 2)
        for k in range(runs):
            m, p = simcheck.run(ex, cycles, k + 1, os.path.join(work, 'sim_' + c['name']), rom, os.path.join(HERE, 'env', c['env'] + '.v'), c.get('stay', {}))
            ml = max(ml, m); pcs |= p
        r.update(sim_cycles=runs * cycles, sim_maxlag=ml)
        if len(ex.pcs - pcs) > c.get('sim_miss', 0): ok = False
        print(f"  against Icarus Verilog on the RTL, {runs} random runs of {cycles:,} cycles: every register agreed with the graph in every cycle, "
              f"every state was inside one the search had visited; largest lag {ml}, {len(pcs)} of {len(used)} instructions executed", file=log)
    r['seconds'] = time.time() - t0
    return ok, r


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('cases', nargs='*'); ap.add_argument('--list', action='store_true'); ap.add_argument('--work', default=os.path.join(HERE, 'work'))
    ap.add_argument('--lemmas', metavar='ENV'); ap.add_argument('--sim', type=int)
    ap.add_argument('--load'); ap.add_argument('--go'); ap.add_argument('--env', default='free'); ap.add_argument('--lat', type=int, default=16)
    ap.add_argument('--par', type=lambda x: int(x, 0), default=0); ap.add_argument('--enum', default=''); ap.add_argument('--far', type=int, default=0)
    ap.add_argument('--hist', type=int, default=17); ap.add_argument('--loose', action='store_true'); ap.add_argument('--rec-k', type=int, default=2)
    ap.add_argument('--worst', type=int, default=0); ap.add_argument('--limit', type=int); ap.add_argument('--gap', type=int, default=64)
    ap.add_argument('-j', '--jobs', type=int, default=os.cpu_count() or 1)
    ap.add_argument('--anyd', default='', help='registers (0-31) that hold delays of any length beyond far + 31')
    a = ap.parse_args()
    sys.path.insert(0, HERE)
    if a.lemmas:
        import lemmas
        g = build(a.lemmas, a.work); sys.exit(0 if lemmas.main(g, os.path.join(a.work, 'tern.so'), os.path.join(a.work, 'lemmas_' + a.lemmas), a.cases or None) else 1)
    if a.load:
        c = dict(name='case', load=a.load, go=a.go, env=a.env, lat=a.lat, par=a.par, enum=[int(x) for x in a.enum.split(',') if x], far=a.far,
                 hist=a.hist, loose=a.loose, rec_k=a.rec_k, worst=a.worst, limit=a.limit, sim=a.sim or 0, gap=a.gap, anyd=[int(x) for x in a.anyd.split(',') if x], expect='proved')
        ok, r = run_case(c, a.work, jobs=a.jobs); sys.exit(0 if r['verdict'] == 'proved' else 1)
    import cases
    if a.list:
        for c in cases.CASES: print(f"{c['name']:24s} {c.get('expect', 'proved'):7s} {c.get('what', '')}")
        return
    todo = [c for c in cases.CASES if not a.cases or c['name'] in a.cases]
    assert todo and (not a.cases or len(todo) == len(a.cases)), 'no such case'
    bad = []
    for c in todo:
        ok, r = run_case(c, a.work, sim=a.sim, jobs=a.jobs)
        print(f"  {'as expected' if ok else 'NOT AS EXPECTED'} ({c.get('expect', 'proved')})", flush=True)
        if not ok: bad.append(c['name'])
    print(f"LATE: {len(todo) - len(bad)} of {len(todo)} cases as expected" + (f"; not: {', '.join(bad)}" if bad else ''))
    sys.exit(1 if bad else 0)


if __name__ == '__main__': main()
