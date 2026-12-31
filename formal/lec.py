#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Is a gate-level netlist the same machine as the RTL?  A proof, with no test in it.

    python3 formal/lec.py <netlist.v> <cells.lib> [work directory] [faults]       (needs yosys and yosys-abc)

The netlist is the layout's (runs/wokwi/final/nl/tt_um_moirai.nl.v, in the artifacts of a gds run) or any
other made of the PDK's cells.  The library is the PDK's liberty file: Yosys takes from it what each cell
does, so nothing here trusts the cells' simulation models.

What is proved, in three steps.

  The two machines side by side.  The RTL as it stands in src/ and the netlist are given the same inputs in
  every clock cycle, reset among them, and one more output is added: "some output of the two differs".  The
  outputs are the chip's 24 and the 330 pins of the two memories.  Both start with every flip-flop at 0.

  That output never rises.  ABC's signal correspondence (scorr) looks for nets of the two machines that are
  equal, or opposite, or constant in every state reachable from the start, and proves all of them together by
  induction: if they hold in one cycle they hold in the next, for every input.  Nobody tells it which
  flip-flop of the netlist is which register of the RTL, which registers synthesis found to be constant or
  twins of another, or which were built upside down: it finds that, or the proof fails.  At the end the
  whole double machine has been merged away and what is left of the added output is the constant 0.

  Reset leads to that start.  The proof begins where every flip-flop is 0, and a chip does not power up
  there.  So for each machine alone it is proved (Yosys, SAT) that one clock with reset low leaves it in a
  state that does not depend on the state before.  The state the double machine is in after a reset is then
  the one it reaches from the proof's start by one clock with reset low, and the proof covers everything
  after that.  The same question without the reset has to fail, and the script checks that it does.

So: from the first clock with reset low, at every clock and for every input, the netlist puts on the chip's
outputs and on the memories' pins what the RTL puts there.

What the script does about the things that stand in the way:

  The memories are in neither machine.  Each is a box (lec_sram.v) whose output is one free input, the same
  for both machines, and whose 165 input pins are outputs to compare.  That the same macro with the same
  pins gives the same data is taken for granted; nothing else is.

  Cells without logic (fill, taps, decoupling, antenna diodes) and power pins are left out of the netlist.

  Where the RTL says x (it reads the fifteenth of fourteen threads if a thread number is ever 14) the value
  is taken as 0.  The proof is about the states the chip can reach, and it passes: the netlist agrees with
  that reading wherever the chip can get to.

  The proof knows one clock and no clock tree.  So each flip-flop's clock pin is followed back through the
  netlist: it has to arrive at the pin clk through buffers only (inverters in even number).

  And would it notice?  With a number as the fourth argument, that many cells of the netlist are taken at
  random and each in turn gets an inverter on its output; the proof has to fail for every one of them.  One
  cell of the clock tree is inverted as well, for the clock check.

Prints one line that starts with "LEC:" and fails unless the proof is complete, both reset proofs hold and
fail without the reset, the clock check holds and every planted fault is noticed.

Not covered: time (setup and hold are the layout's own check, and the tests run with the layout's delays),
the clock tree beyond its being buffers, the inside of the memory macro, and whether the layout's wires and
transistors are this netlist (the layout-against-schematic check of the flow)."""
import os, re, subprocess, sys, collections, random, tempfile, time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, '..', 'src')
RTL = ['project.v', 'moirai_sys.v', 'moirai_core.v', 'moirai_tape.v', 'moirai_ram.v', 'moirai_host.v', 'moirai_fifo.v']
POWER = {'VDD', 'VSS', 'VPWR', 'VGND', 'VDD!', 'VSS!', 'VDDARRAY!', 'VDDARRAY', 'VNB', 'VPB'}
INPUTS = 3 + 8 + 8 + 2 * 32             # clk, rst_n, ena, ui_in, uio_in and what the two memories read out
JOBS = int(os.environ.get('LEC_JOBS', 0)) or os.cpu_count() or 1
LIMITS = [int(x) for x in os.environ.get('LEC_LIMITS', '1000,30000,0').split(',')]      # conflicts the SAT solver may spend on one candidate (0: as many as it takes); see prove()


def run(cmd, log):
    with open(log, 'w') as f: return subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT).returncode

def yosys(script, base):
    with open(base + '.ys', 'w') as f: f.write(script)
    return run(['yosys', '-q', '-l', base + '.log', base + '.ys'], base + '.out')


class Netlist:
    """One module of cells, kept as text around a list of instances."""
    def __init__(self, path):
        text = open(path).read()
        self.head, body = text.split(';', 1)
        ports = re.search(r'\((.*)\)', self.head, re.S)
        if ports:
            keep = [p.strip() for p in ports.group(1).split(',') if p.strip() not in POWER]
            self.head = self.head[:ports.start(1)] + ', '.join(keep) + self.head[ports.end(1):]
        body = re.sub(r'^\s*(inout|input|output|wire|supply[01])\s+(VPWR|VGND|VDD|VSS)\s*;\s*$', '', body, flags=re.M)
        self.cells = []; self.rest = []; self.dropped = collections.Counter(); pos = 0
        inst = re.compile(r'^\s*([A-Za-z_]\w*)\s+(\\\S+\s|[A-Za-z_]\w*)\s*\((.*?)\)\s*;', re.S | re.M)
        for m in inst.finditer(body):
            kind, name, pins = m.group(1), m.group(2).strip(), m.group(3)
            if kind in ('module', 'input', 'output', 'inout', 'wire', 'assign'): continue
            conns = [[p, n.strip()] for p, n in re.findall(r'\.([\w!]+)\s*\(([^()]*)\)', pins) if p not in POWER]
            self.rest.append(body[pos:m.start()]); pos = m.end()
            if not conns: self.dropped[kind] += 1; continue                # nothing but power: no logic in it
            self.cells.append([kind, name, conns])
        self.tail = body[pos:]; self.extra = []

    def flops(self): return [c for c in self.cells if re.search(r'_s?df', c[0])]

    def write(self, path):
        with open(path, 'w') as f:
            f.write(self.head + ';' + ''.join(self.rest))
            for line in self.extra: f.write('\n ' + line)
            for kind, name, conns in self.cells:
                f.write('\n ' + kind + ' ' + name + ' (' + ', '.join('.%s(%s )' % (p, n) for p, n in conns) + ');')
            f.write(self.tail)

    def plant(self, name, outputs):
        """A fault for the self-test: an inverter on the output of the cell of that name."""
        c = next(c for c in self.cells if c[1] == name); conn = next(x for x in c[2] if x[0] in outputs.get(c[0], ()))
        net = conn[1]; conn[1] = 'lec_fault_n'; self.extra.append('wire lec_fault_n ;')
        self.cells.append(['sg13cmos5l_inv_1', 'lec_fault', [['A', 'lec_fault_n'], ['Y', net]]])


def lib_outputs(lib):
    """Which pins of each cell are outputs, from the liberty file."""
    text = open(lib).read(); out = {}
    cells = list(re.finditer(r'\bcell\s*\(\s*"?(\w+)"?\s*\)', text))
    for i, m in enumerate(cells):
        block = text[m.end():cells[i + 1].start() if i + 1 < len(cells) else len(text)]
        out[m.group(1)] = set(p for p, d in re.findall(r'\bpin\s*\(\s*"?(\w+)"?\s*\)\s*\{[^{}]*?direction\s*:\s*"?(\w+)"?', block) if d == 'output')
    return out


def clocks(n, outputs):
    """The proof takes one clock for granted, so this is looked at apart: each flip-flop's clock pin is followed
    back through cells with one input (buffers, and inverters in even number) and has to arrive at the pin clk.
    Gives the flip-flops for which it does not, and the cells passed on the way."""
    norm = lambda t: re.sub(r'\s', '', t).lstrip('\\'); drv = {}
    for c in n.cells:
        for p, net in c[2]:
            if p in outputs.get(c[0], ()): drv[norm(net)] = c
    bad = []; tree = set(); memo = {}
    def back(net):
        path = []
        while net != 'clk' and net not in memo:
            c = drv.get(net); ins = [x for p, x in c[2] if p not in outputs[c[0]]] if c else []
            if len(ins) != 1 or not re.search(r'_(buf|inv|dlygate\w*)_\d+$', c[0]): break
            path.append((net, 'inv' in c[0], c[1])); net = norm(ins[0])
        good, inv = (True, 0) if net == 'clk' else memo.get(net, (False, 0))
        for net, i, name in reversed(path):
            inv ^= i; memo[net] = (good, inv)
            if good: tree.add(name)
        return good and not inv
    for f in n.flops():
        if not back(norm(next(net for p, net in f[2] if p == 'CLK'))): bad.append(f[1])
    return bad, tree


# One machine, ready for the proof: flattened, the memories' outputs made free inputs and their pins outputs,
# reset as something that happens on the clock (async2sync), every x read as 0.  It is written out twice: for the
# proof itself with every flip-flop starting at 0, and for the reset proof with no start value at all and every
# flip-flop's content brought out as an output.
READY = '''hierarchy -top tt_um_moirai
flatten -noscopeinfo
expose -input w:*.sram.dout
expose w:*.sram.pins
proc; opt_clean
async2sync
setundef -zero
rename tt_um_moirai {name}
design -save plain
setattr -unset init w:*
select -set state t:$*dff* t:$_*DFF*_ %u t:$ff %u t:$_FF_ %u %co1:+[Q] w:* %i
rename -enumerate -pattern lec_state_% @state
expose w:lec_state_* @state
write_rtlil {out}_reset.il
design -load plain
setundef -zero -init
write_rtlil {out}.il
'''

def gold(w):
    rtl = ' '.join(os.path.join(SRC, f) for f in RTL)
    return yosys('read_verilog -DSIM %s\nread_verilog %s/lec_sram.v\n' % (rtl, HERE) + READY.format(name='gold', out=w + '/gold'), w + '/gold')

def gate(w, lib, netlist, tag='gate'):
    return yosys('read_liberty -ignore_miss_func %s\nread_verilog %s/lec_sram.v\nread_verilog %s\n' % (lib, HERE, netlist)
                 + READY.format(name='gate', out='%s/%s' % (w, tag)), '%s/%s' % (w, tag))


def reset(w, tag, name, low=True):
    """One clock with reset low leaves a machine in a state that does not depend on the state before: two copies
    of it, each with any state at all, get the same inputs, and after that clock every flip-flop of the one has
    to hold what it holds in the other.  (With low=False the reset is left high: that must not prove.)
    Gives (proved, number of flip-flop nets compared: a register of the RTL is one net, whatever its width)."""
    base = '%s/reset_%s%s' % (w, tag, '' if low else '_not')
    yosys('''read_rtlil {w}/{tag}_reset.il
copy {name} twin
miter -equiv -make_assert -flatten {name} twin both
hierarchy -top both
sat -seq 2 -set-at 1 in_rst_n {r} -prove-asserts -prove-skip 1 both
'''.format(w=w, tag=tag, name=name, r=int(not low)), base)
    log = open(base + '.log').read(); nets = len(re.findall(r'^  wire [^\n]*\boutput \d+', open('%s/%s_reset.il' % (w, tag)).read(), re.M)) - 5      # less the three output ports and the two memories' pins
    return 'no model found: SUCCESS!' in log, nets


def miter(w, tag, gate_il):
    """The two machines side by side, as one circuit of AND gates and flip-flops with one output, "they differ".
    Gives None, or what is wrong."""
    base = '%s/%s' % (w, tag)
    if yosys('''read_rtlil {w}/gold.il
read_rtlil {gate}
miter -equiv -flatten gold gate miter
hierarchy -top miter
opt_clean
techmap
setundef -zero
opt -fast
dffunmap
setundef -zero
aigmap
opt_clean
write_aiger -zinit -symbols {base}.aig
'''.format(w=w, gate=gate_il, base=base), base + '_miter'): return 'Yosys could not put the two machines side by side (%s_miter.log)' % base
    head = open(base + '.aig', 'rb').readline().split()                  # aig <variables> <inputs> <flip-flops> <outputs> <ands>
    if len(head) != 6 or int(head[2]) != INPUTS or int(head[4]) != 1:
        return 'the double machine has %s inputs and %s outputs, not %d and 1' % (head[2:3], head[4:5], INPUTS)


def prove(w, tag, limits):
    """ABC on the double machine.  A candidate that the SAT solver can neither prove nor refute within a limit of
    conflicts is given up, and too many of those can cost the proof; so with several limits the same proof is
    started once for each, side by side, and the first to succeed ends the others.
    Gives (proved, rounds, given up, the limit it ran with, a line about it)."""
    base = '%s/%s' % (w, tag); t0 = time.time(); runs = []; best = None
    for c in limits:
        log = open('%s_abc%d.log' % (base, c), 'w')
        runs.append((c, subprocess.Popen(['yosys-abc', '-c', 'read_aiger %s.aig; scorr -C %d -v -q; write_aiger %s_left%d.aig' % (base, c, base, c)], stdout=log, stderr=subprocess.STDOUT)))
    while runs and not (best and best[0]):
        time.sleep(1)
        for c, p in [r for r in runs if r[1].poll() is not None]:
            runs.remove((c, p)); log = open('%s_abc%d.log' % (base, c)).read(); name = '%s_left%d.aig' % (base, c)
            left = open(name, 'rb').read().split(b'\n') if os.path.exists(name) else [b'', b'']; after = left[0].split()
            done = len(after) == 6 and after[3] == b'0' and after[5] == b'0' and left[1].strip() == b'0'
            calls = re.search(r'SAT calls : Proof = (\d+)\. Cex = (\d+)\. Fail = (\d+)', log); rounds = len(re.findall(r'^\s*\d+ : C = ', log, re.M))
            got = (done, rounds, int(calls.group(3)) if calls else -1, c, '%d rounds of refinement, %s proofs by SAT, %s candidates refuted, %s given up at %s conflicts; %s; %d minutes' % (
                rounds, calls.group(1) if calls else '?', calls.group(2) if calls else '?', calls.group(3) if calls else '?', c or 'no limit of',
                'nothing is left of the double machine and its output is the constant 0' if done else
                'stopped: the output is not something it can prove constant' if 'no longer a candidate constant' in log else 'NOT merged away (%s_abc%d.log)' % (base, c), (time.time() - t0) / 60))
            if best is None or done or (not best[0] and c == max(limits, key=lambda x: x or 1 << 60)): best = got
    for c, p in runs: p.kill()
    return best


def main(nl, lib, w=None, faults=0):
    w = w or tempfile.mkdtemp(); os.makedirs(w, exist_ok=True); t0 = time.time(); faults = int(faults)
    outputs = lib_outputs(lib); n = Netlist(nl)
    for c in [c for c in n.cells if not c[0].startswith('RM_') and not outputs.get(c[0])]: n.dropped[c[0]] += 1; n.cells.remove(c)
    kinds = collections.Counter(c[0] for c in n.cells); flops = n.flops(); n.write(w + '/gate.v'); wrong = False
    print('netlist: %d cells with logic in %d kinds, %d of them flip-flops; %d left out for having none%s' % (
        len(n.cells), len(kinds), len(flops), sum(n.dropped.values()), ' (%s)' % ', '.join('%s %d' % (k.replace('sg13cmos5l_', ''), v) for k, v in n.dropped.most_common(6)) if n.dropped else ''))
    odd = sorted(k for k in kinds if re.search(r'sg13cmos5l_(dl[hl]|ebufn|einvn|s?lgcp|sdf|sighold)', k))
    if odd: print('  cells this proof has no model for (latches, three-state, clock gates, scan): ' + ' '.join(odd)); wrong = True
    bad, tree = clocks(n, outputs)
    print('  clock: %d of the %d flip-flops are clocked by clk through buffers and nothing else (%d cells in the tree)%s' % (
        len(flops) - len(bad), len(flops), len(tree), '' if not bad else '; NOT: ' + ' '.join(bad[:8])))
    if gold(w) or gate(w, lib, w + '/gate.v'): print('LEC: no result: Yosys could not read the RTL or the netlist (%s/gold.log, gate.log)' % w); sys.exit(1)
    for tag, name, what in (('gold', 'gold', 'RTL'), ('gate', 'gate', 'netlist')):
        yes, count = reset(w, tag, name); no, _ = reset(w, tag, name, low=False)
        print('  reset, %s: one clock with reset low leaves its flip-flops (%d nets of them) in a state that does not depend on the one before: %s; and without the reset it is %s' % (
            what, count, 'proved' if yes else 'NOT proved (%s/reset_%s.log)' % (w, tag), 'not provable, as it must not be' if not no else 'PROVED TOO, which cannot be right'))
        wrong = wrong or not yes or no or not count
    # the planted faults run beside the proof itself
    def fault(k_victim):
        k, victim = k_victim; t = Netlist(nl); t.plant(victim[1], outputs); t.write('%s/fault%d.v' % (w, k))
        bad = gate(w, lib, '%s/fault%d.v' % (w, k), 'fault%d' % k) or miter(w, 'fault%d' % k, '%s/fault%d.il' % (w, k))
        for f in ('fault%d.il' % k, 'fault%d_reset.il' % k, 'fault%d.v' % k): os.path.exists(os.path.join(w, f)) and os.remove(os.path.join(w, f))
        return (True, 0, 0, 0, str(bad)) if bad else prove(w, 'fault%d' % k, LIMITS[:1])
    def whole():
        bad = miter(w, 'proof', w + '/gate.il'); head = open(w + '/proof.aig', 'rb').readline().split() if not bad else []
        return (False, 0, 0, 0, bad) if bad else prove(w, 'proof', LIMITS), head
    rnd = random.Random(1); cells = [c for c in n.cells if not c[0].startswith('RM_') and c[1] not in tree]
    victims = rnd.sample(cells, faults) if faults else []
    with ThreadPoolExecutor(max(1, JOBS)) as pool:
        main_proof = pool.submit(whole); planted = list(pool.map(fault, enumerate(victims)))
        (done, rounds, gave_up, limit, line), head = main_proof.result()
        # a fault whose proof stopped only after candidates had been given up is asked again with the limit that proved the netlist
        again = [k for k, r in enumerate(planted) if not r[0] and r[2] and limit != LIMITS[0]] if done else []
        for k, r in zip(again, pool.map(lambda k: prove(w, 'fault%d' % k, [limit]), again)): planted[k] = r
    if head: print('  the two machines side by side: %s inputs, %s flip-flops and %s AND gates' % (head[2].decode(), head[3].decode(), head[5].decode()))
    print('  the proof: ' + line)
    print('LEC: the netlist is %s; %d minutes' % ('proved to be the RTL, at the chip\'s 24 outputs and the 330 pins of the two memories, from reset on and for every input'
          if done and not wrong and not bad else 'NOT proved to be the RTL', (time.time() - t0) / 60))
    if faults:
        missed = ['%s %s' % (v[0].replace('sg13cmos5l_', ''), v[1]) for v, r in zip(victims, planted) if r[0]]
        caught = [r for r in planted if not r[0]]; clean = sum(1 for r in caught if r[2] == 0)
        print('LEC faults: %d cells of the netlist had their output inverted, one at a time; the proof failed for %d of them%s' % (
            len(planted), len(caught), ' (after %d to %d rounds; for %d of them with no candidate given up before)' % (min(r[1] for r in caught), max(r[1] for r in caught), clean) if caught else ''))
        if missed: print('  NOT noticed: ' + ', '.join(missed))
        if tree:
            t = Netlist(nl); t.plant(next(c[1] for c in t.cells if c[1] in tree), outputs); b2, _ = clocks(t, outputs)
            print('LEC faults: a cell of the clock tree inverted: the clock check then finds %d flip-flops with the wrong clock' % len(b2))
            if not b2: missed.append('clock')
        wrong = wrong or bool(missed)
    if not done or wrong or bad: sys.exit(1)


if __name__ == '__main__':
    if len(sys.argv) < 3: sys.exit(__doc__)
    main(*sys.argv[1:5])
