"""The three facts about the kernel that the search of late.py rests on.

Each says something about ONE step of the kernel from ANY state, reachable or not, so each is a question
about a circuit without memory: two copies of the next-state function are built over the same free inputs
and state, related as the fact says, and ABC proves (`&cec`) that what the fact says of the two next states
cannot fail.  That a fact which holds for every single step holds for every run follows by counting steps.

  shift   The kernel has no absolute time.  Add one to `now`, to every thread's time and to the time of the
          instruction in X, and turn the schedule of the pins by one slot: the next state is the next state
          of the original, shifted the same way, and what the kernel asks of its surroundings is the same.
          Two things are excepted, and the search checks every state it visits for them: the instruction that
          copies the time into a register (it makes a time into data), and a thread number past the last
          thread (it reads a word that does not exist).
  dead    What the search sets to zero cannot matter.  Two states that differ only in the registers of
          stage X while X is empty and is not about to be handed a follow-on instruction, in the registers
          of stage D and the program memory's output while D is empty, and in the instruction register while
          X is empty, ask the same of their surroundings and go to two states that again differ only so.
  timer   A sleeping thread's time matters only by being `now` or not.  Two states that differ only in the
          time of threads that wait for a time, where neither time is now, go to states that differ only
          there, with those times unchanged.  So a timer that is far off can be kept as just "far".

Each proof is followed by the same check with its condition taken away, which has to fail: a miter that
cannot fail proves nothing.
SPDX-License-Identifier: Apache-2.0
"""
import os, re, subprocess, sys
from late import Aig, Layout, NT


class B:
    """a new and-inverter graph, built with hashing"""
    def __init__(s): s.n = 0; s.ands = []; s.h = {}; s.inputs = []
    def inp(s): s.n += 1; s.inputs.append(2 * s.n); return 2 * s.n
    def AND(s, a, b):
        if a > b: a, b = b, a
        if a == 0: return 0
        if a == 1: return b
        if a == b: return a
        if a ^ 1 == b: return 0
        k = (a, b)
        if k not in s.h: s.n += 1; s.h[k] = 2 * s.n; s.ands.append((2 * s.n, a, b))
        return s.h[k]
    def OR(s, a, b): return s.AND(a ^ 1, b ^ 1) ^ 1
    def XOR(s, a, b): return s.OR(s.AND(a, b ^ 1), s.AND(a ^ 1, b))
    def MUX(s, c, a, b): return s.OR(s.AND(c, a), s.AND(c ^ 1, b))
    def any(s, xs):
        r = 0
        for x in xs: r = s.OR(r, x)
        return r
    def all(s, xs): return s.any([x ^ 1 for x in xs]) ^ 1
    def inc(s, bits):
        c = 1; out = []
        for b in bits: out.append(s.XOR(b, c)); c = s.AND(b, c)
        return out
    def write(s, path, out):
        # inputs first, then the ands: renumber
        ren = {0: 0}
        for i, l in enumerate(s.inputs): ren[l >> 1] = i + 1
        for i, (l, a, b) in enumerate(s.ands): ren[l >> 1] = len(s.inputs) + 1 + i
        R = lambda x: 2 * ren[x >> 1] | x & 1
        with open(path, 'w') as f:
            f.write(f'aag {len(s.inputs) + len(s.ands)} {len(s.inputs)} 0 1 {len(s.ands)}\n')
            for l in s.inputs: f.write(f'{R(l)}\n')
            f.write(f'{R(out)}\n')
            for l, a, b in s.ands:
                x, y = R(a), R(b)
                f.write(f'{R(l)} {max(x, y)} {min(x, y)}\n')


def inst(b, aig, ins, lats):
    """one copy of the next-state function: ins[k], lats[k] are literals of b; returns a map from old literal to new"""
    m = [0] * (aig.M + 1)
    for k, l in enumerate(aig.in_lit): m[l >> 1] = ins[k]
    for k, l in enumerate(aig.lat_lit): m[l >> 1] = lats[k]
    r0 = aig.r0.tolist(); r1 = aig.r1.tolist(); lhs = aig.lhs.tolist()
    for v, x, y in zip(lhs, r0, r1): m[v] = b.AND(m[x >> 1] ^ (x & 1), m[y >> 1] ^ (y & 1))
    return lambda lit: m[lit >> 1] ^ (lit & 1)


def prove(b, bad, name, work):
    aag = os.path.join(work, name + '.aag'); aig = os.path.join(work, name + '.aig')
    b.write(aag, bad)
    subprocess.run(['aigtoaig', aag, aig], check=True)
    r = subprocess.run(['yosys-abc', '-c', f'&r {aig}; &ps; &cec -m'], capture_output=True, text=True)
    out = r.stdout + r.stderr
    open(os.path.join(work, name + '.log'), 'w').write(out)
    out = re.sub(r'\x1b\[[0-9;]*m', '', out)
    ok = 'Networks are equivalent' in out and 'NOT EQUIVALENT' not in out
    ands = [ln for ln in out.splitlines() if 'and =' in ln]
    return ok, (ands[0].split('and =')[1].split()[0] if ands else '?'), out


def main(graph, so, work, only=None):
    """graph: the path late.build gives; only: a list of names, or None for all three"""
    os.makedirs(work, exist_ok=True)
    aig = Aig(graph, so); lay = Layout(aig)
    want = lambda nm: only is None or nm in only
    def pos(nm):                                       # latch indices of a register, by bit
        off, w, p = lay.field[nm]
        return {bit: lay.perm[q] for bit, q in p.items()}
    inidx = {l: k for k, l in enumerate(aig.in_lit)}
    iq_in = [inidx[aig.inputs[('imem_q', k)]] for k in range(32)]
    outs = [aig.outputs[('ok', 0)], aig.outputs[('imem_en', 0)]] + [aig.outputs[('imem_addr', k)] for k in range(9)]
    class Res(list):
        def append(s, r):
            nm, ok, k, n = r; list.append(s, r)
            if nm.endswith('(must fail)'): print(f"  {'fails, as it must' if ok else 'DOES NOT FAIL'}: {nm[:-12]}", flush=True)
            else: print(f"  {'proved' if ok else 'FAILED'}: {nm} ({k} bits compared, a miter of {n} gates)", flush=True)
    res = Res()

    one = lambda st, nm: st[pos(nm)[0]]
    if want('shift'):
        # ------------------------------------------------------------------ shift
        b = B(); ins = [b.inp() for _ in range(aig.I)]; s1 = [b.inp() for _ in range(aig.L)]
        def shifted(st):
            t = list(st)
            for nm in ['core.now', 'core.xt'] + [f'core.tm[{i}]' for i in range(NT)]:
                p = pos(nm); assert sorted(p) == list(range(16)), nm
                for k, v in enumerate(b.inc([st[p[k]] for k in range(16)])): t[p[k]] = v
            for i in range(16):
                p = pos(f'core.fut[{i}]'); q = pos(f'core.fut[{(i + 1) & 15}]'); assert sorted(p) == sorted(q)
                for k in p: t[q[k]] = st[p[k]]
            return t
        s2 = shifted(s1)
        f1 = inst(b, aig, ins, s1); f2 = inst(b, aig, ins, s2)
        n1 = shifted([f1(x) for x in aig.lat_next]); n2 = [f2(x) for x in aig.lat_next]
        diff = [b.XOR(x, y) for x, y in zip(n1, n2)] + [b.XOR(f1(o), f2(o)) for o in outs]
        ir = pos('core.ir'); xv = s1[pos('core.xv')[0]]
        irb = lambda k: s1[ir[k]]
        capture = b.all([xv, irb(31) ^ 1, irb(30), irb(29) ^ 1, irb(28) ^ 1, irb(17), irb(16) ^ 1, irb(15) ^ 1, irb(14) ^ 1])   # op 4, fn 8
        # A thread number past the last thread reads a word that does not exist; Yosys makes that a free input, the
        # same for both copies, and a shifted copy would want it shifted.  No visited state has one (the search checks).
        def below(nm, n):
            p = pos(nm); v = [s1[p[k]] for k in range(4)]
            return b.any([b.all([v[k] if x >> k & 1 else v[k] ^ 1 for k in range(4)]) for x in range(n)])
        inrange = b.AND(below('core.dth', NT), below('core.xth', NT))
        ok, n, out = prove(b, b.all([b.any(diff), capture ^ 1, inrange]), 'shift', work)
        res.append(('shift', ok, len(diff), n))
        # the exception is needed: without it the check must fail
        ok0, _, _ = prove(b, b.AND(b.any(diff), inrange), 'shift_no_exception', work)
        res.append(('shift without the exception (must fail)', not ok0, len(diff), ''))

    if want('dead'):
        # ------------------------------------------------------------------- dead
        b = B(); ins1 = [b.inp() for _ in range(aig.I)]; s1 = [b.inp() for _ in range(aig.L)]
        ins2 = list(ins1); s2 = list(s1)
        for k in iq_in: ins2[k] = b.inp()
        SIX = ['core.xth', 'core.xpc', 'core.xt', 'core.xn', 'core.xfl', 'core.xf']; THREE = ['core.dth', 'core.dpc', 'core.dnew']
        grp = {}
        for nm in SIX + THREE + ['core.ir']:
            grp[nm] = sorted(pos(nm).values())
            for q in grp[nm]: s2[q] = b.inp()
        L = lambda nm: [q for n_ in nm for q in grp[n_]]
        one = lambda st, nm: st[pos(nm)[0]]
        def rel(st1, st2, i1, i2):
            """the relation: equal elsewhere, and where they differ it cannot matter; returns (holds, C1 of the pair)"""
            dv = one(st1, 'core.dv'); xv = one(st1, 'core.xv'); dnew = one(st1, 'core.dnew')
            C = b.AND(xv ^ 1, b.OR(dv ^ 1, dnew))
            eq = lambda qs: b.any([b.XOR(st1[q], st2[q]) for q in qs]) ^ 1
            dead = set(L(SIX + THREE + ['core.ir']))
            rest = b.any([b.XOR(st1[q], st2[q]) for q in range(aig.L) if q not in dead]) ^ 1
            iqeq = b.any([b.XOR(i1[k], i2[k]) for k in iq_in]) ^ 1
            return b.all([rest, b.OR(eq(L(SIX)), C), b.OR(eq(L(THREE)), dv ^ 1), b.OR(eq(L(['core.ir'])), xv ^ 1), b.OR(iqeq, dv ^ 1)])
        pre = rel(s1, s2, ins1, ins2)
        f1 = inst(b, aig, ins1, s1); f2 = inst(b, aig, ins2, s2)
        n1 = [f1(x) for x in aig.lat_next]; n2 = [f2(x) for x in aig.lat_next]
        # the memory's output register next cycle: the word read if there is a read (the same word for both), else as before
        en = f1(aig.outputs[('imem_en', 0)])
        word = [b.inp() for _ in range(32)]
        j1 = list(ins1); j2 = list(ins2)
        for k, q in enumerate(iq_in): j1[q] = b.MUX(en, word[k], ins1[q]); j2[q] = b.MUX(en, word[k], ins2[q])
        post = rel(n1, n2, j1, j2)
        same_out = b.any([b.XOR(f1(o), f2(o)) for o in outs]) ^ 1
        ok, n, out = prove(b, b.AND(pre, b.AND(post, same_out) ^ 1), 'dead', work)
        res.append(('dead', ok, aig.L, n))
        # the relation without its conditions is not kept: the check must be able to fail
        pre0 = b.any([b.XOR(s1[q], s2[q]) for q in range(aig.L) if q not in set(L(SIX + THREE + ['core.ir']))]) ^ 1
        ok0, _, _ = prove(b, b.AND(pre0, b.AND(post, same_out) ^ 1), 'dead_no_condition', work)
        res.append(('dead without its conditions (must fail)', not ok0, aig.L, ''))
    if want('timer'):
        # -------------------------------------------------------------- timer
        b = B(); ins = [b.inp() for _ in range(aig.I)]; s1 = [b.inp() for _ in range(aig.L)]; s2 = list(s1)
        nowp = pos('core.now'); now = [s1[nowp[k]] for k in range(16)]
        dv = one(s1, 'core.dv'); xv = one(s1, 'core.xv'); dnew = one(s1, 'core.dnew'); xlive = b.OR(xv, b.AND(dv, dnew ^ 1))
        def is_(nm, n, w=4):
            p = pos(nm); return b.all([s1[p[k]] if n >> k & 1 else s1[p[k]] ^ 1 for k in range(w)])
        tmq = []; conds = []
        for i in range(NT):
            p = pos(f'core.tm[{i}]'); q = [p[k] for k in range(16)]; tmq.append(q)
            for x in q: s2[x] = b.inp()
            ne1 = b.any([b.XOR(s1[x], n_) for x, n_ in zip(q, now)]); ne2 = b.any([b.XOR(s2[x], n_) for x, n_ in zip(q, now)])
            same = b.any([b.XOR(s1[x], s2[x]) for x in q]) ^ 1
            cond = b.all([is_(f'core.st[{i}]', 2, 3), ne1, ne2, b.OR(dv ^ 1, is_('core.dth', i) ^ 1), b.OR(xlive ^ 1, is_('core.xth', i) ^ 1)])
            conds.append(b.OR(same, cond))
        f1 = inst(b, aig, ins, s1); f2 = inst(b, aig, ins, s2)
        n1 = [f1(x) for x in aig.lat_next]; n2 = [f2(x) for x in aig.lat_next]
        alltm = {x for q in tmq for x in q}
        good = [b.XOR(n1[q], n2[q]) ^ 1 for q in range(aig.L) if q not in alltm] + [b.XOR(f1(o), f2(o)) ^ 1 for o in outs]
        for q in tmq:
            eq = b.all([b.XOR(n1[x], n2[x]) ^ 1 for x in q])
            kept = b.all([b.XOR(n1[x], s1[x]) ^ 1 for x in q] + [b.XOR(n2[x], s2[x]) ^ 1 for x in q])
            good.append(b.OR(eq, kept))
        ok, n, out = prove(b, b.AND(b.all(conds), b.all(good) ^ 1), 'timer', work)
        res.append(('timer', ok, aig.L, n))
        ok0, _, _ = prove(b, b.all(good) ^ 1, 'timer_no_condition', work)
        res.append(('timer without its conditions (must fail)', not ok0, aig.L, ''))
    return all(r[1] for r in res)
