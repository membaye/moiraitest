"""Hold the search of late.py against a simulator.

A random run that the environment allows is made with the graph, then given to Icarus Verilog, which runs the
RTL itself (src/moirai_core.v in top.v, with the same environment) and writes down every register in every
cycle.  Three things are compared, cycle by cycle:

  - the graph's state and the RTL's state, bit for bit.  Yosys made the graph; Icarus knows nothing of it.
  - the RTL's state against the search: it must be inside a state that the search visited, and the search's
    own next states must include one that holds where the RTL goes.  A timer the search calls far must be far.
  - the late flag: never.

This cannot show that the search is complete.  It shows that the graph is the RTL, that the names of the state
bits are the right ones, and that shifting the clock, forgetting and deciding do not lose what the RTL does on
the runs tried: each of those would be a way for a proof to be about some other machine.
SPDX-License-Identifier: Apache-2.0
"""
import os, random, subprocess
import numpy as np
from late import ALL, CORE, HERE, NT, S_TIMER, State

INS = [('free', 16), ('sp_go', 1), ('rec_leave', 1), ('tx_ne', 4), ('tx_data', 32), ('dm_hit', 1), ('dm_q', 16),
       ('dm_put_free', 1), ('clr_stat', 1), ('cfg_od', 16)]


def testbench(ex, work, cycles):
    regs = sorted(ex.lay.field)                # every register of the graph, by its name in the RTL
    W = sum(w for _, w in INS)
    v = ['`timescale 1ns/1ps', '`default_nettype none', 'module late_tb;',
         '  reg clk = 0, rst_n = 0; always #5 clk = ~clk;',
         f'  reg [{W - 1}:0] stim [0:{cycles - 1}]; reg [{W - 1}:0] x = 0; integer t = 0, f;',
         '  reg [31:0] rom [0:511]; reg [31:0] iq = 0; wire en; wire [8:0] ad; wire ok, ev_late, ev_spin; wire [7:0] cov;',
         '  always @(posedge clk) if (en) iq <= rom[ad];']
    off = 0; conn = []
    for nm, w in INS: conn.append(f'.{nm}(x[{off + w - 1}:{off}])'); off += w
    for nm, (val, w) in ex.consts.items(): conn.append(f".{nm}({w}'h{val:x})")
    v += ['  late_top dut (.clk(clk), .rst_n(rst_n), .imem_q(iq), .imem_en(en), .imem_addr(ad), .ok(ok), .cov(cov), .ev_late(ev_late), .ev_spin(ev_spin),',
          '    ' + ', '.join(conn) + ');',
          '  initial begin',
          f'    $readmemh("{work}/rom.hex", rom); $readmemh("{work}/stim.hex", stim); f = $fopen("{work}/dump.txt", "w");',
          '    repeat (3) @(negedge clk); rst_n = 1; x = stim[0];',
          f'    for (t = 0; t < {cycles}; t = t + 1) begin',
          '      #1;',
          '      $fdisplay(f, "' + ' '.join(['%h'] * (len(regs) + 2)) + '", ok, iq, ' + ', '.join('dut.' + nm for nm in regs) + ');',
          f'      @(negedge clk); x = stim[t + 1 < {cycles} ? t + 1 : t];',
          '    end',
          '    $fclose(f); $finish;',
          '  end', 'endmodule', '']
    open(os.path.join(work, 'late_tb.v'), 'w').write('\n'.join(v))
    return regs


def run(ex, cycles, seed, work, rom, env, stay):
    """stay: {pin: weight} makes a pin of the environment keep its level more often (a chip select, say).
    Returns (the largest lag seen, the instructions executed)."""
    os.makedirs(work, exist_ok=True)
    aig = ex.a; lay = ex.lay; rng = random.Random(seed); nb = lay.nbytes
    regs = testbench(ex, work, cycles)
    open(os.path.join(work, 'rom.hex'), 'w').write(''.join(f'{w:08x}\n' for w in rom))
    invar = {k: lit >> 1 for k, lit in aig.inputs.items()}
    # ---- 1: a random run the environment allows, by the graph, every value known
    cst = np.zeros(aig.L, dtype=np.uint8); iq = 0; prev = {}; stim = []; lanes = []; gstates = []
    h, l = aig.h, aig.l
    for t in range(cycles):
        vals = {}
        for nm, w in INS:
            if nm == 'tx_ne': vals[nm] = rng.getrandbits(4) if rng.random() < 0.5 else (15 if rng.random() < 0.5 else 0)
            else: vals[nm] = rng.getrandbits(w)
        h[aig.in_var] = 0; l[aig.in_var] = ALL                      # (inputs Yosys added for values the RTL leaves open: 0)
        for v, (a, b) in ex.const.items(): h[v] = a; l[v] = b
        for nm, w in INS:
            for b in range(w):
                v = invar.get((nm, b))
                if v is not None: h[v] = ALL if vals[nm] >> b & 1 else 0; l[v] = 0 if vals[nm] >> b & 1 else ALL
        for v, (a, b) in zip(ex.enum, ex.enumpat): h[v] = a; l[v] = b
        for b, v in enumerate(ex.iq_var): h[v] = ALL if iq >> b & 1 else 0; l[v] = 0 if iq >> b & 1 else ALL
        h[aig.lat_var] = np.where(cst.astype(bool), ALL, np.uint64(0)); l[aig.lat_var] = np.where(cst.astype(bool), np.uint64(0), ALL)
        aig.run()
        okh, okl = (int(x) for x in aig.lit(ex.o_ok))
        cand = [j for j in range(ex.nlane) if okh >> j & 1]
        assert cand and all(not okl >> j & 1 for j in cand), 'the environment allows nothing, or does not know'
        wts = []
        for j in cand:
            w = 1.0
            for k, nm in enumerate(ex.enum_names):
                bit = j >> k & 1
                if nm[0] == 'free' and nm[1] in stay and prev.get(nm) == bit: w *= stay[nm[1]]
                if nm[0] == 'sp_go' and bit: w *= 0.2
            wts.append(w)
        j = rng.choices(cand, wts)[0]
        for k, nm in enumerate(ex.enum_names):
            prev[nm] = j >> k & 1
            vals[nm[0]] = vals[nm[0]] & ~(1 << nm[1]) | (j >> k & 1) << nm[1]
        word = 0; off = 0
        for nm, w in INS: word |= vals[nm] << off; off += w
        stim.append(word); lanes.append(j); gstates.append((cst.copy(), iq))
        if int(aig.lit(ex.o_en)[0]) >> j & 1:
            iq = ex.rom[sum((int(aig.lit(x)[0]) >> j & 1) << b for b, x in enumerate(ex.o_addr))]
        nh = np.where(aig.nx_inv, l[aig.nx_var], h[aig.nx_var])
        cst = ((nh >> np.uint64(j)) & np.uint64(1)).astype(np.uint8)
    W = sum(w for _, w in INS)
    open(os.path.join(work, 'stim.hex'), 'w').write(''.join(f'{x:0{(W + 3) // 4}x}\n' for x in stim))
    # ---- 2: the same run, by Icarus on the RTL
    exe = os.path.join(work, 'late_tb.vvp')
    subprocess.run(['iverilog', '-g2012', '-DNL_SIM', '-o', exe, os.path.join(work, 'late_tb.v'), os.path.join(HERE, 'top.v'), env, CORE], check=True)
    subprocess.run(['vvp', '-n', exe], check=True, stdout=subprocess.DEVNULL)
    # ---- 3: compare
    fields = [lay.field[nm][2] for nm in regs]
    a = ex.start(); maxlag = 0; g = ex.f; pcs = set(); full = (1 << lay.L) - 1
    conc = lambda bits, iq_: ex.canon(State(bits, full & ~bits, iq_))
    with open(os.path.join(work, 'dump.txt')) as f:
        for t, ln in enumerate(f):
            p = ln.split()
            assert 'x' not in ln and 'z' not in ln, f'cycle {t}: the simulator has an unknown value'
            assert p[0] == '1', f'cycle {t}: the simulator says the environment does not allow this'
            hbits = 0
            for pos, txt in zip(fields, p[2:]):
                x = int(txt, 16)
                for bit, q in pos.items(): hbits |= (x >> bit & 1) << q
            gh = lay.pack(gstates[t][0])
            assert gh == hbits and gstates[t][1] == int(p[1], 16), f'cycle {t}: the graph and the simulator differ in ' + \
                ', '.join(sorted(nm for nm, pos in zip(regs, fields) if any((gh ^ hbits) >> q & 1 for q in pos.values()))[:8])
            c = conc(hbits, int(p[1], 16))
            assert not c.get(g['core.ev_late']), f'cycle {t}: the simulator raises the late flag'
            if c.get(g['core.xv']): maxlag = max(maxlag, (-c.get(g['core.xt'])) & 0xffff); pcs.add(c.get(g['core.xpc']))
            assert c.inside(a), f'cycle {t}: the simulator is outside the state the search followed'
            assert a.key(nb) in ex.seen, f'cycle {t}: a state the search never visited'
            if t + 1 == cycles: break
            # the search's states after this one, and among them the most exact that holds where the RTL goes
            nxt = gstates[t + 1]; cn = conc(lay.pack(nxt[0]), nxt[1])
            fit = [n for n, how in ex.expand(a) if how[0] == lanes[t] and cn.inside(n)]
            assert fit, f'cycle {t}: none of the search\'s next states holds what the RTL did.  search: {ex.show(a)}.  RTL goes to: {ex.show(cn)}'
            a = min(fit, key=lambda n: bin(n.h & n.l).count('1'))
            for i in range(NT):
                if cn.get(ex.st[i]) == S_TIMER and not a.known(ex.tm[i]):
                    assert cn.get(ex.tm[i]) is None, f'cycle {t}: thread {i} sleeps {cn.get(ex.tm[i])} more cycles and the search calls that far'
    return maxlag, pcs
