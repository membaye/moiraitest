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
import json, os, subprocess, sys, tempfile, bisect
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import golden, moasm, mosv

class Watched(golden.Golden):
    """The reference model, noting reads of a pin in the cycle it changes by a thread that did not wake on an edge there."""
    def __init__(s, *a, **k):
        super().__init__(*a, **k); s.edge_woken = {}; s.blocked = set(); s.races = []; s.changed = 0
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
        r = super().step(k, T)
        if not r and h.st == golden.PIN: s.blocked.add(k)
        return r

def levels(events, n, first=0):
    """Per-cycle level from [(cycle, level), ...]."""
    ev = sorted(events); out = []; i = 0; cur = first
    for t in range(n):
        while i < len(ev) and ev[i][0] <= t: cur = ev[i][1]; i += 1
        out.append(cur)
    return out

def run_model(words, m, stim, lat):
    pins = {n: p for n, d, p, _ in m['ports']}
    n = stim['cycles'] + lat + 4
    ins = {name: levels(ev, n) for name, ev in stim.get('pins', {}).items()}
    ext = [sum(v[t] << pins[name] for name, v in ins.items()) for t in range(n)]
    tx = [list(stim.get('host', {}).get(str(c), [])) for c in range(4)]
    g = Watched(words, lat=lat, tx=tx)
    outs = [n for n, d, p, _ in m['ports'] if d == 'output']
    wave = []; prev = ext[0]
    it = g.run_until(0, n, lambda t: ext[t], {0: [(0, 0)]})
    for T in range(n):
        g.changed = ext[T] ^ prev; prev = ext[T]
        _, o, oe, _ = next(it)
        wave.append(''.join((str(o >> pins[p] & 1) if oe >> pins[p] & 1 else 'z') for p in outs))
    log = []
    for (T, k, v) in g.recs:
        if 4 <= k < 8: log.append(('PUT', T, k - 4, v))
        elif 8 <= k < 12: log.append(('PUTW', T, k - 8, v))
    log += [('SIG', T, v, 0) for T, v in g.sigs]
    return wave[lat:lat + stim['cycles']], sorted(x for x in log if x[1] < stim['cycles']), g

def run_icarus(src, m, stim, keep=None):
    d = keep or tempfile.mkdtemp(prefix='svcheck'); os.makedirs(d, exist_ok=True)
    n = stim['cycles']; ports = m['ports']
    ins = [p for p in ports if p[1] != 'output']; outs = [p[0] for p in ports if p[1] == 'output']
    ev = {}
    for name, e in stim.get('pins', {}).items():
        for t, v in e: ev.setdefault(t, {})[name] = v
    first = {p[0]: ev.get(0, {}).get(p[0], 0) for p in ins}
    tb = ['`timescale 1ns/1ps', f'`include "{os.path.join(HERE, "..", "sv", "moirai.svh")}"', f'`include "{os.path.abspath(src)}"',
          'module svcheck_tb;', '  import moirai::*;']
    tb += [f'  logic {p[0]} = {first[p[0]]};' for p in ins] + [f'  logic {o};' for o in outs]
    tb.append(f'  {m["name"]} dut ({", ".join(f".{p[0]}({p[0]})" for p in ports)});')
    tb.append('  initial begin')
    for c, bs in stim.get('host', {}).items(): tb += [f"    host_load({c}, 8'd{b});" for b in bs]
    tb.append('  end')
    # every pin change of a cycle is made at once, half a cycle before the cycle's own time
    tb.append('  initial begin'); cur = 0.0
    for t in sorted(k for k in ev if 0 < k < n):
        tb.append(f'    #{t - 0.5 - cur:.1f}; ' + ' '.join(f'{name} = {v};' for name, v in ev[t].items())); cur = t - 0.5
    tb.append('  end')
    tb += ['  initial begin', '    #0.25;', f'    repeat ({n}) begin $display("S %b", {{{", ".join(outs) if outs else "1\'b0"}}}); #1; end',
           '    $finish;', '  end', 'endmodule']
    open(os.path.join(d, 'tb.sv'), 'w').write('\n'.join(tb) + '\n')
    r = subprocess.run(['iverilog', '-g2012', '-o', os.path.join(d, 'tb.vvp'), os.path.join(d, 'tb.sv')], capture_output=True, text=True)
    if r.returncode: raise RuntimeError('iverilog: ' + r.stdout + r.stderr)
    r = subprocess.run(['vvp', '-n', os.path.join(d, 'tb.vvp')], capture_output=True, text=True)
    if r.returncode: raise RuntimeError('vvp: ' + r.stdout + r.stderr)
    wave, log = [], []
    for line in r.stdout.splitlines():
        p = line.split()
        if not p or p[0] not in ('S', 'PUT', 'PUTW', 'SIG'): continue
        if p[0] == 'S': wave.append(p[1].replace('x', 'z') if outs else '')
        else: log.append((p[0], (int(p[1]) + 999) // 1000, int(p[2]), int(p[3]) if p[3].isdigit() else -1))     # -1: an unknown (x) value
    return wave, sorted(x for x in log if x[1] < n)

def check(src, stim, lat=None, keep=None):
    """Returns a dict: ok, races, mismatch (first difference or None), plus sizes."""
    text = open(src).read()
    asm, m = mosv.compile_sv(text); p = moasm.Asm(asm)
    c = moasm.chains(p.words); need = max(v[1] for v in c.values()) + 3
    lat = lat or min(16, max(need, 8))
    mw, ml, g = run_model(p.words, m, stim, lat)
    iw, il = run_icarus(src, m, stim, keep)
    outs = [x[0] for x in m['ports'] if x[1] == 'output']
    res = dict(words=len(p.words), lat=lat, need=need, cycles=stim['cycles'], races=len(g.races), mismatch=None,
               puts=len(ml), late=bool(getattr(g, 'late', 0)), changes=sum(1 for a, b in zip(mw, mw[1:]) if a != b))
    for t, (a, b) in enumerate(zip(mw, iw)):
        if a != b:
            k = next(i for i in range(len(a)) if a[i] != b[i])
            res['mismatch'] = f'cycle {t}: pin {outs[k]} is {a[k]} on the chip model and {b[k]} in the simulator'; break
    if res['mismatch'] is None and ml != il:
        k = next((i for i, (a, b) in enumerate(zip(ml, il)) if a != b), min(len(ml), len(il)))
        res['mismatch'] = f'host record {k}: chip model {ml[k] if k < len(ml) else "nothing"}, simulator {il[k] if k < len(il) else "nothing"}'
    if res['mismatch'] and g.races: res['first_race'] = g.races[0]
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
