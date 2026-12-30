#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A delay file of the layout flow, made ready for Icarus Verilog: the wires' delays moved into the cells.

    python3 sdf_fold.py <in.sdf> max|min <out.sdf>      prints the memories' clock-to-output delay in ps

The flow's file gives every cell its delays (IOPATH) and every branch of every wire its own (INTERCONNECT,
92,660 of them in the 14-thread layout).  Icarus Verilog reads both, but with that many wire delays it does
not get through the first clock cycles in half an hour.  So each wire's delay is added to the cell that
drives it, on the way out of that cell, and the wire entries are left out:

  max (a slow corner, where late data is the danger): the longest branch of the wire;
  min (a fast corner, where early data is):           the shortest.

A wire from one of the chip's inputs has no cell before it; its delay goes to the cells it leads to.  What is
lost is the difference between the branches of one wire: data paths get the worse figure for the question
the corner is there to ask, and the script prints the largest difference it flattened on a clock net, which
bounds what the clock tree's skew can be off by.

Two more things are left out because the simulator cannot take them.  The timing checks (setup, hold, pulse
width): Icarus Verilog does not run them, and they are the timing analysis's business; what this run shows is
whether the chip, with every delay in place, still does what the tests expect.  And the two memories' own
entries: the macro's model has no place for them (and one simulator version stops reading the file at the
dot in their names).  The macro's clock-to-output delay, with its output wires folded in like any other, is
printed instead and given to the wrapper in sram_sdf.v: the longest of all 64 bits for max, the shortest
for min."""
import re, sys

def triple(s): return [float(x) if x else None for x in s.split(':')] if s.strip() else None
def show(t): return '(' + ':'.join('' if x is None else '%.3f' % x for x in t) + ')' if t else '()'
def add(a, b): return a if b is None else [None if x is None else x + (y or 0.0) for x, y in zip(a, b)] if a else a

def main(src, mode, dst):
    pick = max if mode == 'max' else min; text = open(src).read()
    wire = {}; spread = {}; consts = 0                             # driver pin -> [rise triple, fall triple]
    pat = re.compile(r'\(INTERCONNECT (\S+) (\S+) \(([^)]*)\)(?: \(([^)]*)\))?\)')
    for a, b, r, f in pat.findall(text):
        if a.endswith('.L_LO') or a.endswith('.L_HI'): consts += 1; continue          # from a constant: nothing ever travels on it
        key = a if '.' in a.replace('\\.', '') else 'to ' + b      # from a pin of the chip: charge the cell it leads to
        new = [triple(r), triple(f) if f else triple(r)]; old = wire.get(key)
        if old is None: wire[key] = new; spread[key] = [new[0][2] if new[0] else 0.0] * 2
        else:
            wire[key] = [[pick(x, y) for x, y in zip(o, n)] if o and n else o or n for o, n in zip(old, new)]
            if new[0]: spread[key] = [min(spread[key][0], new[0][2]), max(spread[key][1], new[0][2])]
    out = []; pos = 0; cells = 0; sram = []; paths = 0; used = set()
    for m in re.finditer(r' \(CELL\n  \(CELLTYPE "([^"]*)"\)\n  \(INSTANCE ?([^)]*)\)\n(.*?)\n \)\n', text, re.S):
        out.append(text[pos:m.start()]); pos = m.end(); kind, inst, body = m.groups()
        if not inst: continue                                       # the chip itself: only wires in it
        def path(p):
            nonlocal paths
            a, b, r, f = p.group(1), p.group(2), triple(p.group(3)), triple(p.group(4))
            for key in ('%s.%s' % (inst, b), 'to %s.%s' % (inst, a)):
                if key in wire: r, f = add(r, wire[key][0]), add(f, wire[key][1]); used.add(key)
            if kind.startswith('RM_') and a == 'A_CLK': sram.extend(x for t in (r, f) if t for x in t if x is not None)
            paths += 1
            return '(IOPATH %s %s %s %s)' % (a, b, show(r), show(f))
        body = re.sub(r'\(IOPATH (\S+) (\S+) \(([^)]*)\) \(([^)]*)\)\)', path, body)
        body = re.sub(r'\n  \(TIMINGCHECK\n.*?\n  \)(?=\n|$)', '', body, flags=re.S)
        if kind.startswith('RM_'): continue                         # the memory: its figure goes to sram_sdf.v
        cells += 1; out.append(' (CELL\n  (CELLTYPE "%s")\n  (INSTANCE %s)\n%s\n )\n' % (kind, inst, body))
    out.append(text[pos:]); open(dst, 'w').write(''.join(out))
    clock = max([hi - lo for k, (lo, hi) in spread.items() if 'clk' in k] or [0.0])
    lost = sorted(k for k in wire if k not in used)
    odd = [l.strip() for l in text.split('\n') if 'INTERCONNECT' in l and not pat.search(l)]
    sys.stderr.write('%d wire branches folded into %d cells (%d delay paths); %d more come from constants; largest difference between the branches of one clock net: %.3f ns\n' % (
        len(pat.findall(text)) - consts, cells, paths, consts, clock))
    if lost: sys.stderr.write('%d wires found no cell to carry their delay, the first: %s\n' % (len(lost), lost[0]))
    if odd: sys.stderr.write('%d wire entries not understood and left out, the first: %s\n' % (len(odd), odd[0]))
    print(int(round(pick(sram) * 1000)) if sram else 0)

if __name__ == '__main__':
    if len(sys.argv) != 4: sys.exit(__doc__)
    main(*sys.argv[1:4])
