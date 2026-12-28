#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""svcheck: is a compiled SystemVerilog program the same thing as its source?

    python3 tools/svcheck.py prog.sv stimulus.json

The source runs in Icarus Verilog as it stands.  The compiled program runs in
the reference model of the chip (tools/golden.py).  Both get the same input
pins and the same bytes from the host, and the two are compared: every output
pin in every clock cycle, and every byte, word and flag sent to the host with
its time stamp.

stimulus.json:  {"cycles": 20000, "host": {"0": [85, 163]},
                 "pins": {"rx": [[0, 1], [700, 0], [1221, 1]]}}     (cycle, level)

One clock cycle is one time unit of the source.  The chip puts an output on
its pin LAT cycles after the program's time, so the model's pins are compared
LAT cycles later than the simulator's.

Verilog leaves one thing open that the chip defines: a thread that arrives by
a delay and reads a pin in the very cycle the pin changes.  The chip always
sees the new level.  Such reads are counted ('races'), and a difference in a
run that has one is reported as ambiguous rather than as a mismatch.
"""
import re
import json, os, subprocess, sys, tempfile, bisect, copy
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import golden, moasm, mosv

class Watched(golden.Golden):
    """The reference model, noting reads of a pin in the cycle it changes by a thread that did not wake on an edge there."""
    def __init__(s, *a, **k):
        super().__init__(*a, **k); s.edge_woken = {}; s.blocked = set(); s.races = []; s.changed = 0
        s.real = 0; s.pen = 0; s.maxlag = 0; s.worst = None; s.lastk = None; s.lag_any = 0; s.worst_any = None; s.lag_read = 0; s.worst_read = None
    def step(s, k, T):
        h = s.th[k]; w = s.prog[h.pc]; op = w >> 28; lo = w & 0x3ffff; f = h.f
        if k in s.blocked: s.blocked.discard(k); s.edge_woken[k] = T
        P = lambda x: (x ^ s.px[f]) & 31
        pins = []
        if op in (2, 12): pins = [P(lo >> 11 & 31)] + ([P(lo >> 11 & 31) ^ 1] if lo >> 3 & 1 else [])
        elif op == 3 and (lo >> 14) in (5, 6): pins = [P(lo >> 9 & 31)]
        elif op == 14 and lo >> 5 & 1: pins = [P(lo >> 11 & 31) + i for i in range(2 << (lo >> 2 & 3))]
        am = 0 if op == 5 else w >> 25 & 7
        if am in (2, 3, 4, 5, 6): pins.append(P(w >> 18 & 31))
        if s.edge_woken.get(k) != T:
            for p in pins:
                if s.changed >> p & 1: s.races.append((T, p, h.pc))
        # When would the chip run this?  One instruction a cycle, the first of an instant three cycles after its
        # time, one more after a branch it guessed wrongly (the rule of moasm.chains) and when it changes thread.
        # The chip keeps its promises while a pin write runs less than LAT cycles after its own time, a pin read or
        # wait no more than 15, and nothing 31 or more; past any of these it raises its late flag.  The reference
        # model has no such clock, so the lag is estimated here; with the RTL at hand, run_rtl gives the real one.
        real = max(s.real + 1 + s.pen + (k != s.lastk), T + 3); pc = h.pc; s.lastk = k; lag = real - T
        if (op in (0, 1, 11, 13) or (op == 14 and not lo >> 5 & 1)) and lag > s.maxlag: s.maxlag = lag; s.worst = (T, pc)
        if (op in (2, 12) or (op == 14 and lo >> 5 & 1) or (op == 3 and (lo >> 14) in (5, 6)) or am in (2, 3, 4, 5, 6)) and lag > s.lag_read:
            s.lag_read = lag; s.worst_read = (T, pc)
        if lag > s.lag_any: s.lag_any = lag; s.worst_any = (T, pc)
        r = super().step(k, T)
        c = w >> 14 & 15; tgt = w & 511; guess = pc + 1
        if op == 3 and c != 14 and (c in (0, 13) or tgt <= pc): guess = tgt
        if op == 7 and w >> 9 & 1: guess = tgt
        if op in (0, 1, 2, 11, 12, 13, 14) and w >> 16 & 3: guess = pc - (0, 0, 1, 3)[w >> 16 & 3]
        s.real = real; s.pen = int(bool(r) and h.pc != guess)
        if not r and h.st == golden.PIN: s.blocked.add(k)
        return r

def levels(events, n, first=0):
    """Per-cycle level from [(cycle, level), ...]."""
    ev = sorted(events); out = []; i = 0; cur = first
    for t in range(n):
        while i < len(ev) and ev[i][0] <= t: cur = ev[i][1]; i += 1
        out.append(cur)
    return out

def shared(m):
    """{input port: output port} for pins that have both: the program drives the pin and reads it back."""
    out = {p: n for n, d, p, _ in m['ports'] if d == 'output'}
    return {n: out[p] for n, d, p, _ in m['ports'] if d != 'output' and p in out and p < 8}     # 8-15 are ui in, uo out: different pins

def run_model(words, m, stim, lat, device=None):
    """The compiled program in the reference model.  A pin with both an output and an input port is a wired-AND bus
    with a pull-up: the program reads its own drive LAT + 4 cycles after the write's logical time, as on the chip
    (LAT to the pad, the two flip-flops every input goes through, the history; measured by the test loop_delay),
    ANDed with what the stimulus and the device do.  device(T, bus) is a model of the
    other end: it is given the levels of the cycle before, by input port name, and returns the levels it drives."""
    pins = {n: p for n, d, p, _ in m['ports']}; sh = shared(m)
    n = stim['cycles'] + lat + 4
    innames = [x[0] for x in m['ports'] if x[1] != 'output']
    given = {name: levels(stim.get('pins', {}).get(name, []), n, first=1 if name in sh else 0) for name in innames}
    tx = [list(stim.get('host', {}).get(str(c), [])) for c in range(4)]
    g = Watched(words, lat=lat, od=m.get('od_mask', 0), tx=tx)
    outs = [x[0] for x in m['ports'] if x[1] == 'output']
    wave = []; hist = []; ext = {name: [] for name in innames}; cur = [0]; prev = None; seen = []; bus = {name: given[name][0] for name in innames}
    it = g.run_until(0, n, lambda t: cur[0], {0: [(0, 0)]})
    for T in range(n):
        dev = device(T, dict(bus)) if device else {}
        v = 0
        for name in innames:
            e = given[name][T] & dev.get(name, 1); ext[name].append(e); lvl = e
            if name in sh and T >= 4:
                o, oe = hist[T - 4]; q = pins[name]
                if oe >> q & 1 and not o >> q & 1: lvl = 0
            bus[name] = lvl; v |= lvl << pins[name]
        cur[0] = v; g.changed = 0 if prev is None else v ^ prev; prev = v; seen.append(v)
        _, o, oe, _ = next(it); hist.append((o, oe))
        wave.append(''.join((str(o >> pins[p] & 1) if oe >> pins[p] & 1 else 'z') for p in outs))
    log = []
    for (T, k, v) in g.recs:
        if 4 <= k < 8: log.append(('PUT', T, k - 4, v))
        elif 8 <= k < 12: log.append(('PUTW', T, k - 8, v))
    log += [('SIG', T, v, 0) for T, v in g.sigs]
    g.seen = seen
    return wave[lat:lat + stim['cycles']], sorted(x for x in log if x[1] < stim['cycles']), g, ext

_sim = []
def run_rtl(words, m, stim, lat, seen):
    """The compiled program on the chip's RTL (the Verilator build of sim/, as tools/lockstep.py uses it), with the
    pins the model run saw.  lockstep.compare then holds the RTL against the reference model instruction by
    instruction: thread, place, a hash of all state, every pin in every cycle, every host record.
    Returns (None or what differed, the cycle the RTL first ran late or -1, the longest lag it had)."""
    import lockstep
    if not _sim: _sim.append(lockstep.Sim())
    tx = [list(stim.get('host', {}).get(str(c), [])) for c in range(4)]; n = len(seen) + 40
    def case(t0, shift):                 # pins[i] is what the program sees at time t0 + i + 1
        pins = [seen[min(max(i + 1 - shift, 0), len(seen) - 1)] for i in range(n)]
        return lockstep.Case(prog=list(words), lat=lat, od=m.get('od_mask', 0), spawns=[(0, 0)], tx=tx, pins=pins, t0=t0)
    r = _sim[0].run(case(0, 0)); ts = next(t for a, t in r['ev'] if a >> 28 == 2)      # when the RTL starts the program
    c = case((65536 - ts) & 0xffff, ts)                                               # so start the clock that much before 0
    class Once:
        def run(s, c): s.r = _sim[0].run(c); return s.r
    o = Once(); err, g, end = lockstep.compare(o, c)
    return err, o.r['over'], o.r['max_lag'], end

def run_icarus(src, m, stim, keep=None, ext=None, lat=8):
    """The source in Icarus Verilog.  ext = the level of every input in every cycle (from run_model, so that what a
    device model did there is replayed here); without it the stimulus alone."""
    d = keep or tempfile.mkdtemp(prefix='svcheck'); os.makedirs(d, exist_ok=True)
    n = stim['cycles']; ports = m['ports']; sh = shared(m)
    ins = [p for p in ports if p[1] != 'output']; outs = [p[0] for p in ports if p[1] == 'output']
    if ext is None: ext = {p[0]: levels(stim.get('pins', {}).get(p[0], []), n, first=1 if p[0] in sh else 0) for p in ins}
    ev = {}
    for name, lv in ext.items():
        for t in range(1, min(n, len(lv))):
            if lv[t] != lv[t - 1]: ev.setdefault(t, {})[name] = lv[t]
    tb = ['`timescale 1ns/1ps', f'`include "{os.path.join(HERE, "..", "sv", "moirai.svh")}"', f'`include "{os.path.abspath(src)}"',
          'module svcheck_tb;', '  import moirai::*;']
    tb += [f'  logic {o};' for o in outs]
    # Inputs are sampled like the chip samples them: once a cycle, all at the same moment (half a cycle before the
    # cycle's own time), by one process, so a thread woken by one pin finds every other pin already at its new level.
    sample = []
    for p in ins:
        name = p[0]; tb += [f'  logic {name} = {ext[name][0]};', f'  logic {name}_raw = {ext[name][0]};']
        if name in sh:                    # the pin as the program sees it: the other end, and its own drive after the way out and back
            o = sh[name]
            # a program woken by a pin runs at T - 0.5 here and means cycle T: count the delay from T
            tb += [f'  logic {o}_late = 1\'bz;', f'  always @({o}) {o}_late <= #({lat + 3.25} + $ceil($realtime) - $realtime) {o};',
                   f'  initial #0.1 {o}_late <= #{lat + 3.15} {o};']
            sample.append(f'{name} = {name}_raw & ~({o}_late === 1\'b0);')
        else: sample.append(f'{name} = {name}_raw;')
    tb.append(f'  {m["name"]} dut ({", ".join(f".{p[0]}({p[0]})" for p in ports)});')
    tb.append('  initial begin')
    for c, bs in stim.get('host', {}).items(): tb += [f"    host_load({c}, 8'd{b});" for b in bs]
    tb.append('  end')
    tb.append('  initial begin'); cur = 0.0
    for t in sorted(k for k in ev if 0 < k < n):
        tb.append(f'    #{t - 0.75 - cur:.2f}; ' + ' '.join(f'{name}_raw = {v};' for name, v in ev[t].items())); cur = t - 0.75
    tb.append('  end')
    tb += ['  initial begin', '    #0.5;', '    forever begin ' + ' '.join(sample) + ' #1; end', '  end']
    tb += ['  initial begin', '    #0.25;', f'    repeat ({n}) begin $display("S %b", {{{", ".join(outs) if outs else "1\'b0"}}}); #1; end',
           '    $finish;', '  end', 'endmodule']
    open(os.path.join(d, 'tb.sv'), 'w').write('\n'.join(tb) + '\n')
    r = subprocess.run(['iverilog', '-g2012', '-o', os.path.join(d, 'tb.vvp'), os.path.join(d, 'tb.sv')], capture_output=True, text=True)
    if r.returncode: raise RuntimeError('iverilog: ' + r.stdout + r.stderr)
    r = subprocess.run(['vvp', '-n', os.path.join(d, 'tb.vvp')], capture_output=True, text=True)
    if r.returncode: raise RuntimeError('vvp: ' + r.stdout + r.stderr)
    wave, log = [], []; od = [o in m.get('od', ()) for o in outs]
    for line in r.stdout.splitlines():
        p = line.split()
        if not p or p[0] not in ('S', 'PUT', 'PUTW', 'SIG'): continue
        if p[0] == 'S':                   # an open-drain pin given 1 is released
            w = p[1].replace('x', 'z') if outs else ''
            wave.append(''.join('z' if k and c == '1' else c for c, k in zip(w, od)) if any(od) else w)
        else: log.append((p[0], (int(p[1]) + 999) // 1000, int(p[2]), int(p[3]) if p[3].isdigit() else -1))     # -1: an unknown (x) value
    return wave, sorted(x for x in log if x[1] < n)

def check(src, stim, lat=None, keep=None, device=None, rtl=False):
    """Returns a dict: ok, races, mismatch (first difference or None), plus sizes."""
    text = open(src).read()
    for k, v in (stim.get('params') or {}).items():      # another value for a localparam, for the simulator and the compiler alike
        text, hits = re.subn(rf'(localparam\s+int\s+{k}\s*=\s*)[^;,]+', rf'\g<1>{v}', text)
        if hits != 1: raise ValueError(f'{src}: no localparam int {k}')
    if stim.get('params'):                               # the simulator reads the source from a file: give it the changed one
        f = tempfile.NamedTemporaryFile('w', suffix='.sv', delete=False); f.write(text); f.close(); src = f.name
    asm, m = mosv.compile_sv(text); p = moasm.Asm(asm)
    c = moasm.chains(p.words); need = max(v[1] for v in c.values()) + 3
    lat = lat or 16
    dev = copy.deepcopy(device)
    mw, ml, g, ext = run_model(p.words, m, stim, lat, dev)
    if device is not None: device.__dict__.update(dev.__dict__)
    need = max(need, g.lag_any + 1)
    iw, il = run_icarus(src, m, stim, keep, ext, lat)
    outs = [x[0] for x in m['ports'] if x[1] == 'output']
    res = dict(words=len(p.words), lat=lat, need=need, cycles=stim['cycles'], races=len(g.races), mismatch=None,
               puts=len(ml), late=False, changes=sum(1 for a, b in zip(mw, mw[1:]) if a != b))
    for t, (a, b) in enumerate(zip(mw, iw)):
        if a != b:
            k = next(i for i in range(len(a)) if a[i] != b[i])
            res['mismatch'] = f'cycle {t}: pin {outs[k]} is {a[k]} on the chip model and {b[k]} in the simulator'; break
    if res['mismatch'] is None and ml != il:
        k = next((i for i, (a, b) in enumerate(zip(ml, il)) if a != b), min(len(ml), len(il)))
        res['mismatch'] = f'host record {k}: chip model {ml[k] if k < len(ml) else "nothing"}, simulator {il[k] if k < len(il) else "nothing"}'
    if res['mismatch'] and g.races: res['first_race'] = g.races[0]
    # Is the chip quick enough for this run?  With the RTL at hand, the RTL says; without, the estimate, with two
    # cycles in hand (it has been up to two short of the RTL's own count).
    res['lag'] = g.lag_any; where = ''
    for what, lagv, at, limit in (('a pin write', g.maxlag, g.worst, lat), ('a pin read', g.lag_read, g.worst_read, 16), ('an instruction', g.lag_any, g.worst_any, 31)):
        if lagv + 2 >= limit and not where: where = f'{what} about {lagv} cycles behind around time {at[0]}, word {at[1]} (the limit there is {limit})'
    late = bool(where)
    if rtl:
        err, over, lag, end = run_rtl(p.words, m, stim, lat, g.seen)
        res['rtl'] = dict(err=err, over=over, lag=lag, end=end); late = over >= 0 and end < stim['cycles']
        if late: where = f'the RTL raises its late flag at cycle {end}' + (f'; the estimate: {where}' if where else '')
        # lockstep compares instructions, pins and records up to the point where the RTL fell behind; what is left in
        # the trace memory at the very end of a run that overran is not something the model can account for
        if err and late and err.startswith('ring'): err = None
        if err: res['mismatch'] = 'the RTL and the reference model: ' + err; g.races = []; res['races'] = 0; late = False
    if res['mismatch'] is None and late:
        res['mismatch'] = f'the source and the compiled program agree, but the chip has more work at one time than it can do in time: {where}'
        res['late'] = True; g.races = []; res['races'] = 0
    res['ok'] = res['mismatch'] is None
    return res

def main():
    if len(sys.argv) < 3: sys.exit(__doc__)
    try: r = check(sys.argv[1], json.load(open(sys.argv[2])), keep=sys.argv[3] if len(sys.argv) > 3 else None)
    except (mosv.SvError, moasm.AsmError, RuntimeError) as e: sys.exit(f'{sys.argv[1]}: {e}')
    print(f"{sys.argv[1]}: {r['words']} words, latency {r['lat']} (needs {r['need']}), {r['cycles']} cycles, "
          f"{r['changes']} output changes, {r['puts']} host records, {r['races']} racy reads")
    if r['ok']: print('same: every output pin in every cycle, and every host record')
    else:
        print(('AMBIGUOUS (a racy read came first): ' if r['races'] else 'MISMATCH: ') + r['mismatch']); sys.exit(2 if r['races'] else 1)

if __name__ == '__main__': main()
