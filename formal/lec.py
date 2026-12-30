#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Is a gate-level netlist the same machine as the RTL?  A proof, register by register.

    python3 formal/lec.py <netlist.v> <cells.lib> [work directory] [faults]          (needs yosys)

The netlist is the layout's (runs/wokwi/final/nl/tt_um_moirai.nl.v, in the artifacts of a gds run) or any
other made of the PDK's cells.  The library is the PDK's liberty file: Yosys takes from it what each cell
does, so nothing here trusts the cells' simulation models.

What is proved.  Both designs are flattened, and every net that has the same name in both becomes a pair.
Synthesis and layout keep the names of the registers, so every flip-flop of the netlist is in one, and so
is every output of the chip and every pin of the two memories.  Two things are proved of the pairs.

  The start.  Give each design a state of its own, any state at all, and one clock with reset low: at the
  next clock every pair agrees, for every input (one SAT problem over both designs; and the script checks
  that the same question without the reset does not prove).

  The step.  Give the RTL any state, let the netlist read the RTL's value wherever it reads a paired net
  (which is what "all pairs agree" means), and give any inputs, reset or not: after one more clock each
  pair agrees again (equiv_simple, one proof for each pair; a pair that is not a register is proved from
  the pairs before it in the same clock).

So from the first clock under reset on, at every clock and for every input, the netlist puts on the chip's
outputs and on the memories' pins what the RTL puts there.

What the script does about the things that stand in the way, each of which it reports:

  The memories are in neither design.  Each is replaced by a box (lec_sram.v) whose output is one free
  value, the same in both designs, and whose inputs are gathered in one wire, so that every pin of a
  memory is among the pairs.  The same memory with the same pins gives the same output; that is taken
  for granted, and it is all that is.

  Cells without logic (fill, taps, decoupling, antenna diodes) and power pins are left out of the netlist.

  Synthesis knows three kinds of things about the RTL that the RTL, read as it stands, does not say.  A
  register that can never leave its reset value has become a constant.  One that always holds what
  another holds has become that other.  And a register that holds a thread number never holds 14 or 15,
  where the RTL would index fourteen threads with four bits and Verilog calls the result x
  (formal/lec/core_props.vh puts that into one wire).  Which registers are constants and twins is asked
  of Yosys' own optimiser, run on a copy of the RTL, and then none of it is believed: all of these
  statements together are proved of the RTL alone, by induction from reset, before anything leans on
  them.  The pair proofs then take them as given in the RTL's state.

  A register that resets to 1 is built from a flip-flop that resets to 0 with an inverter on either side,
  and where everything that reads it wants the inverted value, the net with the register's name is gone
  and the flip-flop has no partner.  For each such flip-flop the script looks for the register it is: it
  gives the flip-flop's output, inverted, the name of a candidate register and asks for the proof of that
  one pair.  A wrong candidate fails its proof, so the search can only find true partners.  What it adds
  to the netlist for that (an inverter to carry the name, and a second one in front of the readers)
  leaves every signal of the netlist as it was.

  The proof knows one clock and no clock tree.  So each flip-flop's clock pin is followed back through the
  netlist: it has to arrive at the pin clk through buffers only (inverters in even number).

  And would it notice?  With a number as the fourth argument, that many cells of the netlist are taken at
  random and each in turn gets an inverter on its output; the pairs that the cell reaches are asked for
  again, and at least one of them has to fail.  One cell of the clock tree is inverted as well, for the
  clock check.

Prints one line that starts with "LEC:" and fails unless the start and every pair are proved, every
flip-flop is in a pair, the outputs and the memories' pins are among the pairs, the clock check holds and
every planted fault is noticed.  A flip-flop or a net of the netlist that is in no pair is free in the proof: that can
make a proof fail, never pass.

Not covered: time (setup and hold are the layout's own check), the clock tree beyond its being buffers,
the inside of the memory macro, and whether the layout's wires and transistors are this netlist (the
layout-against-schematic check of the precheck)."""
import os, re, subprocess, sys, collections, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, '..', 'src')
RTL = ['project.v', 'moirai_sys.v', 'moirai_core.v', 'moirai_tape.v', 'moirai_ram.v', 'moirai_host.v', 'moirai_fifo.v']
FACTS = ['\\sys.core.lec_ids']          # wires of formal/lec/*.vh that the proof has to show are always 1
POWER = {'VDD', 'VSS', 'VPWR', 'VGND', 'VDD!', 'VSS!', 'VDDARRAY!', 'VDDARRAY', 'VNB', 'VPB'}
TOKEN = re.compile(r"(\\\S+)|(\d+'[bodhBODH][0-9a-fA-FxzXZ_?]+)|([A-Za-z_][\w$]*)")
WORDS = {'assign', 'wire', 'input', 'output', 'inout', 'module', 'endmodule', 'supply0', 'supply1'}


def yosys(script, log):
    with open(log + '.ys', 'w') as f: f.write(script)
    return subprocess.run(['yosys', '-q', '-l', log, log + '.ys'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode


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
        self.tail = body[pos:]
        decl = ''.join(self.rest) + self.tail
        self.vectors = set(re.findall(r'^\s*(?:wire|input|output|inout)\s*\[[^\]]*\]\s*(\\\S+|\w+)\s*;', decl, re.M))
        self.scalars = set(re.findall(r'^\s*(?:wire|input|output|inout)\s+(\\\S+|\w+)\s*;', decl, re.M))
        self.extra = []

    def flops(self): return [c for c in self.cells if re.search(r'_s?df', c[0])]

    def hide(self, names):
        """Every net and every cell whose name is not a name of the RTL gets a made-up one (_n12_, _c12_).
        Layout and synthesis give their own names to nets, and a net can carry such a name beside the RTL's;
        with only the RTL's names left, the pairs are made on the nets that matter and nothing else is public."""
        bases = set(re.sub(r'\[\d+\]$', '', x) for x in names); new = {}
        def one(m):
            t = m.group(1) or m.group(3)
            if not t or t in WORDS: return m.group(0)
            key = '\\' + t.lstrip('\\')
            if key in names or key in bases: return m.group(0)
            if t not in new: new[t] = '_n%d_' % len(new)
            return new[t]
        ren = lambda text: TOKEN.sub(one, text)
        for i, c in enumerate(self.cells):
            if not c[0].startswith('RM_'): c[1] = '_c%d_' % i                 # the memories keep their names: the script finds them by it
            for conn in c[2]: conn[1] = ren(conn[1])
        self.rest = [ren(x) for x in self.rest]; self.tail = ren(self.tail)        # declarations and assigns
        self.extra = [ren(x) for x in self.extra]
        declared = set(m.group(3) for m in TOKEN.finditer(''.join(self.rest) + self.tail + ''.join(self.extra)) if m.group(3))
        self.extra += ['wire %s ;' % v for v in new.values() if v not in declared]
        return len(new)

    def write(self, path):
        with open(path, 'w') as f:
            f.write(self.head + ';' + ''.join(self.rest))
            for line in self.extra: f.write('\n ' + line)
            for kind, name, conns in self.cells:
                f.write('\n ' + kind + ' ' + name + ' (' + ', '.join('.%s(%s )' % (p, n) for p, n in conns) + ');')
            f.write(self.tail)

    def net(self, bit):
        """How this netlist writes the RTL's bit (\\a.b[3], as Yosys names it), declaring it if it has no such net."""
        m = re.fullmatch(r'(.*)\[(\d+)\]', bit)
        if bit in self.scalars or bit[1:] in self.scalars: return bit if not re.fullmatch(r'\\\w+', bit) else bit[1:]
        if m and (m.group(1) in self.vectors or m.group(1)[1:] in self.vectors):
            base = m.group(1) if not re.fullmatch(r'\\\w+', m.group(1)) else m.group(1)[1:]
            return '%s [%s]' % (base, m.group(2))
        self.scalars.add(bit); self.extra.append('wire %s ;' % bit)
        return bit

    def driven(self, outputs):
        """Every net that something in the netlist drives, written as the RTL's bits are."""
        norm = lambda t: '\\' + re.sub(r'\s', '', t).lstrip('\\'); d = set()
        for kind, name, conns in self.cells:
            for p, net in conns:
                if p in outputs.get(kind, ()) or (kind.startswith('RM_') and p == 'A_DOUT'):
                    for part in (net.strip('{} ').split(',') if '{' in net else [net]): d.add(norm(part))
        for lhs in re.findall(r'\bassign\s+([^=;]+)=', ''.join(self.rest) + self.tail): d.add(norm(lhs))
        return d

    def plant(self, name, outputs, names):
        """A fault for the self-test: an inverter on the output of the cell of that name.  Gives the RTL's names
        that the output reaches, through cells and through one flip-flop, where the proof would have to notice."""
        norm = lambda t: '\\' + re.sub(r'\s', '', t).lstrip('\\'); c = next(c for c in self.cells if c[1] == name)
        conn = next(x for x in c[2] if x[0] in outputs.get(c[0], ())); net = conn[1]
        conn[1] = 'lec_fault_n'; self.extra.append('wire lec_fault_n ;')
        self.cells.append(['sg13cmos5l_inv_1', 'lec_fault', [['A', 'lec_fault_n'], ['Y', net]]])
        readers = collections.defaultdict(list); bases = set(re.sub(r'\[\d+\]$', '', x) for x in names)
        for d in self.cells:
            for p, x in d[2]:
                if p not in outputs.get(d[0], ()): readers[norm(x)].append(d)
        known = lambda x: x in names or x + '[0]' in names
        reach = set(); todo = [norm(net)]; seen = set(todo)
        while todo:
            x = todo.pop()
            if known(x): reach.add(x if x in names else x + '[0]'); continue
            for d in readers.get(x, ()):
                for p, y in d[2]:
                    if p in outputs.get(d[0], ()) and norm(y) not in seen: seen.add(norm(y)); todo.append(norm(y))
        return reach

    def name_inverted(self, flop, bit, outputs, n):
        """The flip-flop's output, inverted, gets the name of the RTL's bit, and whatever read the output reads
        that name through a second inverter.  No signal of the netlist changes.  False if it cannot be done."""
        q = next(net for p, net in flop[2] if p == 'Q'); g = self.net(bit); norm = lambda s: re.sub(r'\s', '', s)
        drivers = [c for c in self.cells for p, net in c[2] if p in outputs.get(c[0], ()) and norm(net) == norm(g)]
        if drivers:                                                         # the name is there already: fine if it is this output inverted
            d = drivers[0]
            if not ('inv' in d[0] and any(p == 'A' and net == q for p, net in d[2])): return False
        else:
            self.cells.append(['sg13cmos5l_inv_1', 'lec_name_%d' % n, [['A', q], ['Y', g]]])
        back = 'lec_read_%d' % n; self.extra.append('wire %s ;' % back)
        for c in self.cells:
            if c is flop or c[1] == 'lec_name_%d' % n or (drivers and c is drivers[0]): continue
            for conn in c[2]:
                if conn[1] == q and conn[0] not in outputs.get(c[0], ()): conn[1] = back
        self.cells.append(['sg13cmos5l_inv_1', 'lec_back_%d' % n, [['A', g], ['Y', back]]])
        return True


def lib_outputs(lib):
    """Which pins of each cell are outputs, from the liberty file."""
    text = open(lib).read(); out = {}
    cells = list(re.finditer(r'\bcell\s*\(\s*"?(\w+)"?\s*\)', text))
    for i, m in enumerate(cells):
        block = text[m.end():cells[i + 1].start() if i + 1 < len(cells) else len(text)]
        out[m.group(1)] = set(p for p, d in re.findall(r'\bpin\s*\(\s*"?(\w+)"?\s*\)\s*\{[^{}]*?direction\s*:\s*"?(\w+)"?', block) if d == 'output')
    return out


def gold_registers(path):
    """{bit: reset value} for every register bit of the RTL, from a dump of its flip-flops."""
    regs = {}
    for m in re.finditer(r'  cell (\$\w+) [^\n]*\n(.*?)\n  end', open(path).read(), re.S):
        body = m.group(2); w = int(re.search(r'parameter \\WIDTH (\d+)', body).group(1))
        q = re.search(r'connect \\Q ([^\n]*)', body).group(1); q = q.split('# \\Q ', 1)[1] if '# \\Q ' in q else q
        bits = q.strip().strip('{}').split()
        rv = re.search(r"parameter \\ARST_VALUE (?:\d+'([01x]+)|(\d+))", body)
        val = (rv.group(1) or bin(int(rv.group(2)))[2:]).rjust(w, '0') if rv else 'x' * w
        if len(bits) == w:
            for b, v in zip(bits, val): regs[b] = v
    return regs


def gold_aliases(paths):
    """Which names are one net, and which nets are a constant, in dumps of the RTL: {name: set of names}, {name: '0' or '1'}.
    Read from the connections the dump lists, with their comments.  The plain dump gives the names that are one
    net as written (a port and what is connected to it); the dump of a copy that Yosys has optimised adds what
    its optimiser did to registers: one that can never leave its reset value has become a constant, and two that
    always hold the same have become one net.  Both are hints here, never facts: each becomes a pair to prove."""
    group = {}; const = {}
    def find(x):
        while group.setdefault(x, x) != x: group[x] = group[group[x]]; x = group[x]
        return x
    def bits(x, n):                                                      # "\\port" against a list of n bits, or the list itself
        x = x.strip()
        if x.startswith('{'): return x.strip('{} ').split()
        return [x] if n == 1 else ['%s[%d]' % (x, i) for i in range(n - 1, -1, -1)]
    item = r"(\{[^}]*\}|\\\S+(?: \[\d+\])?|\d+'[01x]+)"
    for path in paths:
        if not os.path.exists(path): continue
        for m in re.finditer(r'^  connect [^#\n]*#\s+' + item + r'\s+' + item + r'\s*$', open(path).read(), re.M):
            l, r = m.group(1).replace(' [', '['), m.group(2).replace(' [', '[')
            n = max(len(l.strip('{} ').split()) if l.startswith('{') else 1, len(r.strip('{} ').split()) if r.startswith('{') else 1)
            if "'" in r and not r.startswith('{'): r = '{ ' + ' '.join("1'" + c for c in r.split("'")[1].rjust(n, '0')) + ' }'
            for a, b in zip(bits(l, n), bits(r, n)):
                if a.startswith('\\') and b.startswith('\\'): group[find(a)] = find(b)
                elif a.startswith('\\') and b in ("1'0", "1'1"): const[a] = b[-1]
    sets = collections.defaultdict(set)
    for x in list(group): sets[find(x)].add(x)
    alias = {x: sets[find(x)] for x in group}
    for x in list(const):
        for y in alias.get(x, ()): const.setdefault(y, const[x])
    return alias, const


GATE = '''read_liberty -ignore_miss_func {lib}
read_verilog {here}/lec_sram.v
read_verilog {gate}
hierarchy -top tt_um_moirai
flatten -noscopeinfo
expose -input w:*.sram.dout
rename -hide w:_*_.* w:_*_
setattr -set keep 1 w:* w:$* %d
opt_clean
async2sync
splitnets; opt_clean
rename tt_um_moirai gate
design -stash gate
read_rtlil {w}/gold.il
{facts}design -stash gold
design -copy-from gold -as gold gold
design -copy-from gate -as gate gate
equiv_make gold gate equiv
hierarchy -top equiv
setattr -set keep 1 equiv/t:$equiv
clean -purge
cd equiv
'''


JOBS = int(os.environ.get('LEC_JOBS', 0)) or os.cpu_count() or 1
ONLY = os.environ.get('LEC_ONLY')      # for trying things out: prove only the pairs with this in the name, and say so


def merge(w, lib, assume, gate, tag):
    """The RTL and one netlist in one design, a pair for every name they share: [(cell, RTL's side, netlist's side, name)]."""
    if yosys(GATE.format(lib=lib, here=HERE, gate=gate, w=w, facts=assume) + 'write_rtlil %s/%s.il\n' % (w, tag), '%s/%s.log' % (w, tag)): return None
    one = lambda x: re.sub(r' \[', '[', x.strip()); pairs = []
    for m in re.finditer(r'^  cell \$equiv ([^\n]*)\n((?:    [^\n]*\n)*?)  end', open('%s/%s.il' % (w, tag)).read(), re.M):
        c = {}                                                              # a dump may give the names in a comment: "connect \A $pub@1  # \A \name"
        for port, val in re.findall(r'connect \\([ABY]) ([^\n]+)', m.group(2)):
            c[port] = one(val.split('#', 1)[1].strip()[2:] if '#' in val else val)
        pairs.append((m.group(1).split('#')[-1].strip(), c['A'], c['B'], c['Y']))
    return pairs


def base(w, lib, pairs, reset=True):
    """The start of the induction, asked for directly: each design with a state of its own, any state at all, one
    clock with reset low, and at the next clock every pair has to agree, for every input.  Here the netlist reads
    its own nets, not the RTL's.  True if proved.  (With reset=False the reset is left high: that must not prove.)"""
    ports = ('uo_out', 'uio_out', 'uio_oe', 'ui_in', 'uio_in', 'ena', 'clk', 'rst_n'); tag = 'base' if reset else 'base_not'
    ys = sorted(set(y[1:] for _, a, b, y in pairs if re.sub(r'\[\d+\]$', '', y[1:]) not in ports))
    with open('%s/%s.sel' % (w, tag), 'w') as f: f.write(''.join('gold/%s\ngate/%s\n' % (y, y) for y in ys))
    yosys(GATE.split('read_rtlil {w}/gold.il')[0].format(lib=lib, here=HERE, gate=w + '/gate.v', w=w) + """read_rtlil {w}/gold.il
design -copy-from gate -as gate gate
select -read {w}/{tag}.sel
expose
select -clear
miter -equiv -make_assert -flatten gold gate miter
hierarchy -top miter
sat -seq 2 -set-at 1 in_rst_n {r} -prove-asserts -prove-skip 1 miter
""".format(w=w, tag=tag, r=int(not reset)), '%s/%s.log' % (w, tag))
    log = open('%s/%s.log' % (w, tag)).read()
    return len(re.findall(r'New module port: gate/', log)) == len(ys) and 'no model found: SUCCESS!' in log


def prove(w, tag, todo, jobs):
    """Asks Yosys for the proof of each pair, the work shared out over several processes: (proved, failed, no verdict)."""
    jobs = max(1, min(jobs, len(todo) // 50 or 1)); procs = []
    for k in range(jobs):
        base = '%s/%s.%d' % (w, tag, k)
        with open(base + '.sel', 'w') as f: f.write(''.join('equiv/%s\n' % c for c, _ in todo[k::jobs]))
        with open(base + '.ys', 'w') as f:
            f.write('read_rtlil %s/%s.il\ncd equiv\nselect -read %s.sel\nselect -add t:$assume\nequiv_simple -seq 1 -set-assumes\n' % (w, tag, base))
        procs.append(subprocess.Popen(['yosys', '-q', '-l', base + '.log', base + '.ys'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    ok = []; failed = []
    for k, p in enumerate(procs):
        p.wait(); text = open('%s/%s.%d.log' % (w, tag, k)).read()
        for name, verdict in re.findall(r'Trying to prove \$equiv for ([^\n]+?):\s*(success!|failed\.)', text):
            (ok if verdict == 'success!' else failed).append(re.sub(r' \[', '[', name))
    seen = set(ok) | set(failed)
    return ok, failed, [y for _, y in todo if y not in seen]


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
        path = []; inv = 0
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


def main(nl, lib, w=None, faults=0):
    w = w or tempfile.mkdtemp(); os.makedirs(w, exist_ok=True); t0 = time.time(); faults = int(faults)
    outputs = lib_outputs(lib); n = Netlist(nl)
    for c in [c for c in n.cells if not c[0].startswith('RM_') and not outputs.get(c[0])]: n.dropped[c[0]] += 1; n.cells.remove(c)
    kinds = collections.Counter(c[0] for c in n.cells)
    print('netlist: %d cells with logic in %d kinds; %d left out for having none%s' % (
        len(n.cells), len(kinds), sum(n.dropped.values()), ' (%s)' % ', '.join('%s %d' % (k.replace('sg13cmos5l_', ''), v) for k, v in n.dropped.most_common(6)) if n.dropped else ''))
    odd = sorted(k for k in kinds if re.search(r'sg13cmos5l_(dl[hl]|ebufn|einvn|s?lgcp|sdf|sighold)', k))
    if odd: print('  cells this proof has no model for (latches, three-state, clock gates, scan): ' + ' '.join(odd))
    print('  ' + '  '.join('%s %d' % (k.replace('sg13cmos5l_', ''), v) for k, v in kinds.most_common(12)) + '  ...')
    # the RTL, once
    rtl = ' '.join(os.path.join(SRC, f) for f in RTL)
    if yosys('''read_verilog -DSIM -DFORMAL -I{here}/lec {rtl}
read_verilog {here}/lec_sram.v
hierarchy -top tt_um_moirai
flatten -noscopeinfo
expose -input w:*.sram.dout
proc; opt_clean
splitnets; opt_clean
select t:$adff t:$dff t:$dffe t:$adffe
write_rtlil -selected {w}/gold_ff.il
select -clear
tee -q -o {w}/gold_wires.txt select -list w:*
design -save plain
simplemap t:$adff t:$dff t:$dffe t:$adffe
opt -full
write_rtlil {w}/gold_opt.il
design -load plain
async2sync
opt_clean
rename tt_um_moirai gold
write_rtlil {w}/gold.il
'''.format(rtl=rtl, here=HERE, w=w), w + '/gold.log'): sys.exit('LEC: no result: Yosys could not read the RTL (%s/gold.log)' % w)
    regs = gold_registers(w + '/gold_ff.il'); norm = lambda s: '\\' + re.sub(r'\s', '', s).lstrip('\\')
    names = set('\\' + x.split('/', 1)[1].strip() for x in open(w + '/gold_wires.txt') if '/' in x and not x.split('/', 1)[1].startswith('$'))
    flops = n.flops(); q = {id(f): next(net for p, net in f[2] if p in ('Q', 'Q_N')) for f in flops}
    bases = set(re.sub(r'\[\d+\]$', '', x) for x in names); known = lambda f: norm(q[id(f)]) in names or norm(q[id(f)]) in bases or re.sub(r'\[\d+\]$', '', norm(q[id(f)])) in names
    named = set(x for f in flops if known(f) for x in (norm(q[id(f)]), norm(q[id(f)]) + '[0]')); lost = [f for f in flops if not known(f)]
    print('registers: %d bits in the RTL, %d of them reset to 1; %d flip-flops in the netlist, %d drive a net with a name of the RTL, %d do not' % (
        len(regs), sum(v == '1' for v in regs.values()), len(flops), len(flops) - len(lost), len(lost)))
    # What synthesis knows about the RTL and the RTL, as read here, does not say.  A register that can never
    # leave its reset value is taken out and what read it is simplified; so is one that always holds what another
    # holds; and a thread number is never 14 or 15.  Which registers those are is asked of Yosys' own optimiser,
    # run on a copy of the RTL, and then nothing of it is believed: every such statement is proved of the RTL
    # alone, by induction from reset, before the comparison may lean on it.
    present = n.driven(outputs); strip = lambda b: re.sub(r'\[\d+\]$', '', b); there = lambda b: b in present or strip(b) in present
    alias, const = gold_aliases([w + '/gold.il', w + '/gold_opt.il']); plain, _ = gold_aliases([w + '/gold.il'])
    ties = []; twins = []; alone = []
    for b, v in sorted(regs.items()):
        if any(there(x) for x in plain.get(b, {b}) | {b}): continue
        twin = next((x for x in sorted(alias.get(b, ())) if there(x) and x in names), None)
        if const.get(b) == v: ties.append(b)
        elif twin: twins.append((b, twin))
        else: alone.append(b)
    def facts(kind):
        c = ['cd gold', 'add -wire lec_zero 1', "connect -set lec_zero 1'0"]
        for b in ties: c.append('add -%s lec_zero -if %s' % (kind, b[1:]) if regs[b] == '0' else 'add -%s %s' % (kind, b[1:]))
        for b, t in twins: c += ['add -%s %s -if %s' % (kind, b[1:], t[1:]), 'add -%s %s -if %s' % (kind, t[1:], b[1:])]
        for f in FACTS: c.append('add -%s %s' % (kind, f[1:]))
        return '\n'.join(c) + '\ncd\n'
    print('  %d register bits of the RTL are not in the netlist: %d said to be constant, %d to be the twin of another, %d neither (nothing reads them)' % (
        len(ties) + len(twins) + len(alone), len(ties), len(twins), len(alone)))
    yosys('read_rtlil %s/gold.il\n' % w + facts('assert') + 'cd gold\nsat -tempinduct -prove-asserts -set-at 1 rst_n 0 -seq 1 -maxsteps 2\n', w + '/facts.log')
    log = open(w + '/facts.log').read(); proved = 'Induction step proven: SUCCESS!' in log
    print('  %d statements about the RTL alone (%d constants, %d twins, %d about thread numbers): %s' % (
        len(ties) + len(twins) + len(FACTS), len(ties), len(twins), len(FACTS), 'proved by induction from reset' if proved else 'NOT proved (%s/facts.log)' % w))
    if not proved: print('LEC: no result: what the comparison would lean on is not proved'); sys.exit(1)
    assume = facts('assume')
    def build(extra=()):
        t = Netlist(nl)
        for i, (name, bit) in enumerate(hints + list(extra)):
            if not t.name_inverted(next(c for c in t.cells if c[1] == name), bit, outputs, i): return None
        made = t.hide(names); t.write(w + '/gate.v'); return made
    # a partner for each flip-flop that has lost its name: a register that resets to 1 and has no flip-flop of its name
    cands = [b for b, v in sorted(regs.items()) if v == '1' and b not in named]; hints = []
    for f in lost[:40]:
        found = None
        for b in [c for c in cands if c not in [h[1] for h in hints]]:
            if build([(f[1], b)]) is None: continue
            sel = 'w:' + re.sub(r'[\[\]\\]', '?', b[1:])
            yosys(GATE.format(lib=lib, here=HERE, gate=w + '/gate.v', w=w, facts=assume) + 'equiv_simple -seq 1 -set-assumes %s %%ci1\n' % sel, w + '/try.log')
            if re.search(r'Proved [1-9]\d* previously unproven', open(w + '/try.log').read()): found = b; break
        if found: hints.append((f[1], found))
        print('  flip-flop %s (output %s): %s' % (f[1], q[id(f)], 'is %s, inverted: proved' % found[1:] if found else 'no register found for it among %s' % [c[1:] for c in cands]))
    made = build()
    print('  %d nets of the netlist have no name of the RTL; %d names of the RTL to pair by' % (made, len(names)))
    bad, tree = clocks(n, outputs)
    print('  clock: %d of the %d flip-flops are clocked by clk through buffers and nothing else (%d cells in the tree)%s' % (
        len(flops) - len(bad), len(flops), len(tree), '' if not bad else '; NOT: ' + ' '.join(bad[:8])))
    # the proof
    pairs = merge(w, lib, assume, w + '/gate.v', 'equiv')
    if pairs is None: print('LEC: no result (Yosys could not put the two designs together; see %s/equiv.log)' % w); sys.exit(1)
    have = set(y for _, a, b, y in pairs); want = ['\\%s[%d]' % (o, i) for o in ('uo_out', 'uio_out', 'uio_oe') for i in range(8)]
    mems = sorted(set(re.sub(r'\[\d+\]$', '', y) for y in have if y.endswith(']') and '.pins[' in y))
    want += ['%s[%d]' % (m, i) for m in mems for i in range(165)]
    missing = [x for x in want if x not in have]
    paired = lambda f: norm(q[id(f)]) in have or norm(q[id(f)]) + '[0]' in have or any(h[0] == f[1] and h[1] in have for h in hints)
    inpair = sum(1 for f in flops if paired(f))
    same = [y for _, a, b, y in pairs if a == b]; todo = [(c, y) for c, a, b, y in pairs if a != b]
    print('  %d pairs: %d are one net in both (an input, or the same constant), %d to prove; %d of them are the outputs of flip-flops' % (len(pairs), len(same), len(todo), inpair))
    print('  among the pairs: %d of the 24 output bits of the chip, and %d of the %d pins of %d memories' % (
        sum(x in have for x in want[:24]), sum(x in have for x in want[24:]), len(want) - 24, len(mems)))
    first = base(w, lib, pairs); never = not base(w, lib, pairs, reset=False)
    print('  the start: from any state of either, one clock under reset makes every pair agree: %s; and without the reset it is %s' % (
        'proved' if first else 'NOT proved (%s/base.log)' % w, 'not provable, as it must not be' if never else 'PROVED TOO, which cannot be right'))
    if ONLY: todo = [(c, y) for c, y in todo if re.search(ONLY, y)]
    ok, failed, lost_ = prove(w, 'equiv', todo, JOBS)
    print(('LEC: ' if not ONLY else 'LEC, ONLY THE %d PAIRS WITH "%s" IN THE NAME: ' % (len(todo), ONLY)) + '%d pairs of bits with the same name in the RTL and in the netlist; %d are one net in both, %d proved equal, %d not; %d flip-flops of %d in a pair; %d minutes' % (
        len(pairs), len(same), len(ok), len(failed) + len(lost_), inpair, len(flops), (time.time() - t0) / 60))
    wrong = bool(failed or lost_ or missing or bad or odd or len(mems) != 2 or inpair != len(flops) or not first or not never)
    if failed: print('  not proved: ' + '  '.join('%s %d' % x for x in collections.Counter(re.sub(r'\[\d+\]', '', y)[1:] for y in failed).most_common(40)))
    if lost_: print('  no verdict for %d pairs (see %s/equiv.*.log)' % (len(lost_), w))
    if missing: print('  not among the pairs: ' + ' '.join(x[1:] for x in missing[:20]))
    if inpair != len(flops): print('  flip-flops in no pair: ' + ' '.join(f[1] for f in flops if not paired(f))[:400])
    if wrong: sys.exit(1)
    # Would it have noticed?  One cell of the netlist is given an inverter on its output, and the pairs that the
    # cell reaches are asked for again: at least one of them has to fail.
    if faults:
        import random
        rnd = random.Random(1); cells = [c for c in n.cells if not c[0].startswith('RM_') and c[1] not in tree and any(p in outputs.get(c[0], ()) for p, _ in c[2])]
        found = 0; tried = 0; missed = []; t1 = time.time()
        while tried < faults:
            victim = rnd.choice(cells); t = Netlist(nl)
            for i, (name, bit) in enumerate(hints): t.name_inverted(next(c for c in t.cells if c[1] == name), bit, outputs, i)
            reach = t.plant(victim[1], outputs, names)
            if not reach: continue                                           # drives nothing that has a name: try another
            tried += 1; t.hide(names); t.write(w + '/fault.v')
            fp = merge(w, lib, assume, w + '/fault.v', 'fault')
            sel = [(c, y) for c, a, b, y in (fp or []) if y in reach and a != b]; rnd.shuffle(sel); failf = []; asked = 0
            for lo, hi in ((0, 12), (12, 120), (120, len(sel))):                # a few first: one failure is enough
                if not failf and sel[lo:hi]: failf = prove(w, 'fault', sel[lo:hi], JOBS)[1]; asked = min(hi, len(sel))
            if failf: found += 1
            else: missed.append('%s %s (%d pairs reached, %d asked)' % (victim[0].replace('sg13cmos5l_', ''), victim[1], len(reach), asked))
        print('LEC faults: %d cells of the netlist had their output inverted, one at a time; the proof failed for %d of them; %d minutes' % (tried, found, (time.time() - t1) / 60))
        t = Netlist(nl); c = next(c for c in t.cells if c[1] in tree) if tree else None
        if c:
            t.plant(c[1], outputs, names); b2, _ = clocks(t, outputs)
            print('LEC faults: a cell of the clock tree inverted: the clock check then finds %d flip-flops with the wrong clock' % len(b2))
            if not b2: missed.append('clock tree cell ' + c[1])
        if missed: print('  NOT noticed: ' + '; '.join(missed)); sys.exit(1)
    if ONLY: sys.exit(2)


if __name__ == '__main__':
    if len(sys.argv) < 3: sys.exit(__doc__)
    main(*sys.argv[1:5])
