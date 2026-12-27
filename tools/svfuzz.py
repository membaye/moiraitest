#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""svfuzz: random SystemVerilog programs, compiled and compared with a simulator.

    python3 tools/svfuzz.py [programs] [seed]

Each program is written at random from the subset tools/mosv.py compiles,
given random input waveforms and host bytes, and run twice: the source in
Icarus Verilog, the compiled code in the reference model of the chip.  Every
output pin in every cycle and every record sent to the host must agree
(tools/svcheck.py).

The generator keeps to programs whose behaviour Verilog defines: threads that
run side by side own different pins, variables and host channels, and the
branches of a join_any move in time steps that cannot coincide.  A run in
which a thread reads a pin in the very cycle it changes is set aside as
ambiguous if it differs.
"""
import os, random, sys, tempfile, json
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import svcheck, mosv, moasm, golden
RTL = os.path.exists(os.path.join(HERE, '..', 'sim', 'obj', 'sys_tb'))      # sh sim/build.sh: then the RTL runs each program too

class Gen:
    def __init__(s, R):
        s.R = R; s.lines = []; s.ind = 2; s.nvar = 0
        s.ins = ['a', 'b']; s.outs = [f'o{i}' for i in range(5)]
        s.extra = []; s.taskdefs = []; s.bg = False
        # The chip runs one instruction a cycle, and may fall at most LAT cycles behind.  Three programs in four are
        # written to stay inside that (delays long enough for the work between them); the rest are left to overrun.
        s.paced = R.random() < 0.75
        # Half the programs have a pin they both drive and read: two ports on pin 5, sometimes open-drain.
        s.bus = R.random() < 0.5; s.od = R.random() < 0.5
        if s.bus: s.ins.append('w'); s.outs.append('w_o')
    def w(s, text): s.lines.append('  ' * s.ind + text)
    def var(s): s.nvar += 1; return f'v{s.nvar}'
    def small(s): return s.R.choice([24, 30, 40, 48, 64, 100, 127] if s.paced else [1, 2, 3, 5, 8, 13, 40, 100, 127])
    def delay(s, own, step=1):
        """A delay statement; with step > 1 every delay is a multiple of it."""
        R = s.R; k = R.random()
        if step > 1: return f'#{step * R.randint(1, 12)};'
        if k < 0.55: return f'#{s.small()};'
        if k < 0.75: return f'#{R.choice([128, 200, 521, 1042, 260, 781, 300])};'
        if k < 0.9 and own['vars']: return f'#(({R.choice(own["vars"])} & {R.choice([7, 31, 255])}) + {24 if s.paced else 1});'
        return f'#{s.small()};'
    def expr(s, own, depth=0):
        R = s.R; vs = own['vars']
        k = R.random()
        if not vs or k < 0.25: return str(R.choice([0, 1, 2, 3, 7, 8, 255, 256, 511, 512, 1000, 0x5555, 0xffff, R.randrange(65536)]))
        if k < 0.5 or depth > 1: return R.choice(vs)
        if k < 0.6: return f'({s.expr(own, depth + 1)} {R.choice(["<<", ">>"])} {R.randint(0, 17)})'
        if k < 0.65: return f'~{R.choice(vs)}'
        if k < 0.7: return f'{R.choice(vs)}[{R.randint(8, 15)}:{R.randint(0, 7)}]'
        return f'({s.expr(own, depth + 1)} {R.choice(["+", "-", "&", "|", "^"])} {s.expr(own, depth + 1)})'
    def cond(s, own, pins=True):
        R = s.R; vs = own['vars']; k = R.random()
        if pins and k < 0.3: return R.choice(['', '!']) + R.choice(s.ins)
        if not vs: return R.choice(s.ins) if pins else '1'
        v = R.choice(vs)
        if k < 0.5: return f'{v} {R.choice(["==", "!=", "<", ">=", ">", "<="])} {s.expr(own, 2)}'
        if k < 0.6: return f'{v}[{R.choice([0, 15, R.randint(0, 15)])}]'
        if k < 0.7: return f'{v} == 0'
        if k < 0.85 and pins: return f'({s.cond(own, pins)}) {R.choice(["&&", "||"])} ({s.cond(own, pins)})'
        return f'!({v} < {s.expr(own, 2)})'
    def stmts(s, own, n, depth, step=1, waits=True):
        for _ in range(n):
            k = len(s.lines); s.stmt(own, depth, step, waits)
            if s.paced and s.R.random() < 0.8 and not s.lines[-1].lstrip().startswith(('#', '@', 'wait')): s.w(s.delay(own, step))
    def stmt(s, own, depth, step=1, waits=True):
        R = s.R; k = R.random(); vs = own['vars']; outs = own['outs']
        if k < 0.16 and outs:
            s.w(f"{R.choice(outs)} = {R.choice(['0', '1', '1', '0', chr(39) + 'z', chr(49) + chr(39) + 'b0'])};")
            if R.random() < 0.6: s.w(s.delay(own, step))
        elif k < 0.30: s.w(s.delay(own, step))
        elif k < 0.38 and vs: s.w(f'{R.choice(vs)} = {s.expr(own)};')
        elif k < 0.40 and vs and step == 1:
            v = R.choice(vs); s.w(f'{v} = $time;' if R.random() < 0.5 else f'{v} = $time - {R.choice(vs)};')
        elif k < 0.45 and vs and outs:
            v = R.choice(vs); o = R.choice(outs)
            if R.random() < 0.5: s.w(f'{o} = {v}[0]; {v} = {v} >> 1;')
            else: s.w(f'{o} = {R.choice(["", "~"])}{v}[{R.choice([0, 15])}];')
        elif k < 0.50 and vs and waits:
            v = R.choice(vs); s.w(f'{v} = ' + (f'{{{R.choice(s.ins)}, {v}[15:1]}};' if R.random() < 0.5 else f'{{{v}[14:0], {R.choice(s.ins)}}};'))
        elif k < 0.57 and waits: s.w(R.choice([f'@(posedge {R.choice(s.ins)});', f'@(negedge {R.choice(s.ins)});', f'@({R.choice(s.ins)});',
                                                f'wait ({R.choice(s.ins)});', f'wait (!{R.choice(s.ins)});']))
        elif k < 0.62 and own['ch'] is not None:
            if R.random() < 0.5 and vs: s.w(f'if (!host_empty({own["ch"]})) host_get({own["ch"]}, {R.choice(vs)});') if False else s.w(f'host_put({own["ch"]}, {s.expr(own, 1) if R.random() < 0.3 else (R.choice(vs) if vs else "7")}' + R.choice(['', ' >> 8']) + ');')
            else: s.w(R.choice([f'host_sig({R.randint(0, 15)});', f'host_put16({own["ch"]}, {R.choice(vs) if vs else 99});']))
        elif k < 0.66 and own['get'] > 0 and vs: own['get'] -= 1; s.w(f'host_get({own["ch"]}, {R.choice(vs)});')
        elif k < 0.76 and depth < 3:
            s.w(f'if ({s.cond(own, waits)}) begin'); s.ind += 1; s.stmts(own, R.randint(1, 3), depth + 1, step, waits); s.ind -= 1
            if R.random() < 0.5: s.w('end else begin'); s.ind += 1; s.stmts(own, R.randint(1, 3), depth + 1, step, waits); s.ind -= 1
            s.w('end')
        elif k < 0.86 and depth < 3:
            n = R.choice([1, 2, 3, 4, 8, 9, 16, 32, 33, 40]) if R.random() < 0.8 or not vs else f'({R.choice(vs)} & {R.choice([3, 7, 15])})'
            s.w(f'repeat ({n}) begin'); s.ind += 1
            # short bodies exercise the chip's own loop counter
            s.stmts(own, R.choice([1, 1, 2, 2, 3, 4]), depth + 1, step, waits); s.w(s.delay(own, step)); s.ind -= 1; s.w('end')
        elif k < 0.90 and depth < 2 and vs:
            v = R.choice(vs); s.w(f'{v} = {v} & {R.choice([3, 7, 15])};'); s.w(f'while ({v} != 0) begin'); s.ind += 1
            inner = dict(own, vars=[x for x in vs if x != v])
            s.stmts(inner, R.randint(1, 3), depth + 1, step, waits); s.w(f'{v} = {v} - 1; {s.delay(own, step)}'); s.ind -= 1; s.w('end')
        elif k < 0.97 and depth < 2 and own['forks'] > 0 and len(outs) >= 2: s.fork(own, depth)
        else: s.w(s.delay(own, step))
    def split(s, own, n):
        """Share out what a thread owns among n branches."""
        R = s.R; outs = list(own['outs']); R.shuffle(outs); vs = list(own['vars']); R.shuffle(vs)
        parts = [dict(outs=outs[i::n], vars=vs[i::n], ch=None, get=0, forks=0) for i in range(n)]
        parts[0]['ch'] = own['ch']; parts[0]['get'] = own['get']; own['get'] = 0
        return parts
    def drive(s, own, step=1):
        """A statement that is sure to move a pin now and then."""
        R = s.R
        if not own['outs'] or not own['vars']: return s.w(s.delay(own, step))
        v = R.choice(own['vars']); o = R.choice(own['outs'])
        s.w(f'{v} = {v} + {R.choice([1, 3, 0x1021, 0x8001, 255])}; {o} = {R.choice(["", "~"])}{v}[{R.choice([0, 15])}]; {s.delay(own, step)}')
    def fork(s, own, depth):
        R = s.R; own['forks'] -= 1; n = R.randint(2, 3); how = R.choice(['join', 'join', 'join_any', 'join_any'])
        parts = s.split(own, n)
        s.w('fork')
        s.ind += 1
        for i, p in enumerate(parts):
            # in a join_any every branch moves in steps of 16 from its own offset, so no two act in the same cycle
            step = 16 if how == 'join_any' else 1
            s.w('begin'); s.ind += 1
            if how == 'join_any': s.w(f'#{i + 1};')
            s.stmts(p, R.randint(2, 5), depth + 1, step, waits=how != 'join_any')
            if R.random() < 0.5: s.drive(p, step)
            if how == 'join_any': s.w(f'#{16 * R.randint(1, 30)};')
            s.ind -= 1; s.w('end')
        s.ind -= 1; s.w(how)
        if how == 'join_any':
            s.w('disable fork;')
            s.w('#32;')                                # back to a whole step before the next join_any
    def task_fork(s, own):
        """Calls of one task side by side, each in a frame of its own.  The task's bit times are different primes and its
        loop count is another prime, so no two calls ever act in the same cycle."""
        R = s.R; n = R.randint(2, 4); how = R.choice(['join', 'join_any'])
        count = R.choice([5, 7]); times = R.sample([37, 41, 43, 47, 53, 59, 61, 67] if s.paced else [3, 11, 13, 17, 19, 23, 29, 31], n)
        res = s.var(); s.extra.append(res); ch = 1
        body = ['    logic [15:0] x;', '    x = t;', f'    repeat ({count}) begin', '      #(t);']
        body += R.sample(['      x = x + t;', f'      host_put({ch}, x);', '      if (a) x = x ^ t;', '      x = {b, x[15:1]};', f'      host_put16({ch}, x);',
                          '      if (x[0]) x = x >> 1;', f'      if (!host_empty({ch})) host_get({ch}, x);'], R.randint(1, 4))
        body += ['    end', f'    {res} = x;']
        s.taskdefs += ['  task automatic work(input logic [15:0] t);'] + body + ['  endtask']
        s.w('fork'); s.ind += 1
        for i, tm in enumerate(times): s.w(f'work({tm});')
        s.ind -= 1; s.w(how)
        if how == 'join_any': s.w('disable fork;')
        s.w(f'host_put16({own["ch"]}, {res});'); s.w('#1;')
    def background(s, own):
        """A branch that runs beside the rest from here on, with pins and variables of its own."""
        R = s.R
        if len(own['outs']) < 2 or len(own['vars']) < 2: return
        mine = dict(outs=[own['outs'].pop()], vars=[own['vars'].pop()], ch=None, get=0, forks=0); s.bg = True
        own['forks'] = 0                                 # a later join would wait for this branch; a later disable fork could stop it in the cycle it acts
        s.w('fork'); s.ind += 1; s.w('forever begin'); s.ind += 1
        s.stmts(mine, R.randint(0, 2), 2); s.drive(mine); s.w(f'#{s.small()};')
        s.ind -= 1; s.w('end'); s.ind -= 1; s.w('join_none')
    def program(s):
        R = s.R; nin = R.choice([1, 1, 2]); tasky = nin == 1 and R.random() < 0.4
        outs = list(s.outs); R.shuffle(outs)
        nv = R.randint(1, 2) if tasky else R.randint(2, 3); vs = [s.var() for _ in range(nv)]
        own = [dict(outs=outs[i::nin], vars=vs[i::nin], ch=i, get=R.randint(0, 6), forks=R.choice([0, 1, 1, 2]), top=True, ntop=nin) for i in range(nin)]
        body = []
        for i in range(nin):
            s.lines = []; s.ind = 2; s.bg = False
            if s.paced: s.w(f'#{20 + 28 * i};')                 # the start of the program is an instant like any other
            if R.random() < 0.3: s.background(own[i])
            s.stmts(own[i], R.randint(2, 6), 0)
            if tasky and not s.bg: s.task_fork(own[i])
            s.stmts(own[i], R.randint(1, 4), 0)
            if R.random() < 0.8:
                s.w('forever begin'); s.ind += 1; s.stmts(own[i], R.randint(1, 5), 1); s.drive(own[i]); s.ind -= 1; s.w('end')
            body.append(s.lines)
        ports = [f'(* pin = {8 + i} *) input logic {n}' for i, n in enumerate(s.ins[:2])] + [f'(* pin = {i} *) output logic {n}' for i, n in enumerate(s.outs[:5])]
        if s.bus: ports += [f'(* pin = 5{", open_drain" if s.od else ""} *) output logic w_o', '(* pin = 5 *) input logic w']
        t = ['module fuzz (' + ', '.join(ports) + ');', '  import moirai::*;',
             '  logic [15:0] ' + ', '.join(f'{v} = {R.choice([0, 1, 255, 0x8000, R.randrange(65536)])}' for v in vs + s.extra) + ';']
        t += s.taskdefs
        for b in body: t += ['  initial begin'] + b + ['  end']
        return '\n'.join(t + ['endmodule']) + '\n', s.bus

def stimulus(R, cycles, nbytes, bus=False):
    pins = {}
    if bus:                                              # the other end of the bus: mostly released, pulled low now and then
        ev = [(0, 1)]; t = R.randint(1, 600)
        while t < cycles: ev.append((t, 1 - ev[-1][1])); t += R.randint(1, 60 if ev[-1][1] == 0 else 900)
        pins['w'] = ev
    for n in ('a', 'b'):
        ev = [(0, R.randint(0, 1))]; t = R.randint(1, 300); style = R.choice([40, 400, 3000])
        while t < cycles: ev.append((t, 1 - ev[-1][1])); t += R.randint(1, style)
        pins[n] = ev
    return dict(cycles=cycles, pins=pins, host={str(c): [R.randrange(256) for _ in range(nbytes)] for c in range(2)})

def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    seed = sys.argv[2] if len(sys.argv) > 2 else '1'
    d = tempfile.mkdtemp(prefix='svfuzz'); src = os.path.join(d, 'fuzz.sv')
    tally = dict(same=0, ambiguous=0, refused=0, mismatch=0, livelock=0, late=0); refusals = {}; words = cyc = chg = recs = 0; lagdiff = {}; buses = 0
    for i in range(n):
        R = random.Random(f'{seed}/{i}')
        text, bus = Gen(R).program(); open(src, 'w').write(text)
        stim = stimulus(R, R.choice([3000, 8000, 20000]), 12, bus)
        try: r = svcheck.check(src, stim, keep=d, rtl=RTL)
        except mosv.SvError as e:
            tally['refused'] += 1; k = str(e).split(': ', 1)[1][:40]; refusals[k] = refusals.get(k, 0) + 1; continue
        except (golden.Livelock, moasm.AsmError) as e:
            if isinstance(e, moasm.AsmError) and 'zero-time loop' not in str(e) and 'does not fit' not in str(e): raise
            tally['livelock'] += 1; continue
        words += r['words']; cyc += r['cycles']; chg += r['changes']; recs += r['puts']
        if RTL and r['rtl']['lag'] < 31: lagdiff[r['rtl']['lag'] - r['lag']] = lagdiff.get(r['rtl']['lag'] - r['lag'], 0) + 1
        if r['ok']: tally['same'] += 1; buses += bus
        elif r['late']: tally['late'] += 1
        elif r['races']: tally['ambiguous'] += 1
        else:
            tally['mismatch'] += 1; keep = f'/tmp/svfuzz_{seed}_{i}'
            os.makedirs(keep, exist_ok=True); open(keep + '/fuzz.sv', 'w').write(text); json.dump(stim, open(keep + '/stim.json', 'w'))
            print(f'MISMATCH {seed}/{i}: {r["mismatch"]}   (kept in {keep})', flush=True)
    print(f'{n} programs: {tally["same"]} the same in every cycle, {tally["ambiguous"]} set aside as ambiguous, '
          f'{tally["refused"]} refused by the compiler, {tally["livelock"]} without a way for time to pass, '
          f'{tally["late"]} the same but with more work in one instant than the chip has time for, {tally["mismatch"]} MISMATCHES')
    print(f'{buses} of the programs that were the same had a pin they both drive and read')
    print(f'compared: {cyc:,} cycles, {chg:,} output changes, {recs:,} host records, {words:,} words of program')
    if RTL: print('each compiled program also ran on the RTL, held against the reference model instruction by instruction; '
                  'longest lag, RTL minus estimate: ' + ', '.join(f'{k:+d}: {v}' for k, v in sorted(lagdiff.items())))
    if refusals: print('refused: ' + '; '.join(f'{v} x {k}' for k, v in sorted(refusals.items(), key=lambda z: -z[1])))
    sys.exit(1 if tally['mismatch'] else 0)

if __name__ == '__main__': main()
