#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What Verilator's counters say after a run: python3 tools/coverage.py coverage.dat [--check]

Prints, for each source file, how many lines, branches and signal bits were reached, then every line and branch
that never was, with its text, and the signals with bits that never changed.  With --check, fails if a line or
branch is unreached that is not in EXPECTED below: those are the ones the random programs of lockstep cannot
reach by construction, each with the reason and with what does reach it."""
import re, sys, os, collections
here = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')

# source text of a line that lockstep leaves unreached -> why, and what covers it instead
EXPECTED = {
    'function integer pow2ceil(input integer n);': 'worked out when the design is built, not when it runs',
    'begin pow2ceil = 1; while (pow2ceil < n) pow2ceil = pow2ceil << 1; end': 'the same',
    "if (clr_stat) max_lag <= 5'd0;": 'the host clears the flags: host port tests (host_port, every test that reads the lag)',
    'S_POP: if (tx_ne[wp[i][1:0]]) begin st[i] <= S_READY; tm[i] <= now; end':
        'a byte arrives for a thread that waits in pop.  When it arrives is real time, which the model does not have, so lockstep '
        'fills the FIFOs before the run.  Proved in formal/ (the waits); used by every test that sends',
    'if (kill_all) begin': 'the host stops every thread: proofs of kill, and every protocol test (Chip.kill)',
    "for (i = 0; i < NT; i = i + 1) st[i] <= S_FREE;": 'the same',
    "for (i = 0; i < FD; i = i + 1) fut[i] <= 48'd0;": 'the same',
    "if (clr) begin ovf <= 1'b0; dropped <= 1'b0; end": 'the host clears the flags',
    "if (ps_v & ~leave_s & ~frozen) dropped <= 1'b1;": 'an edge record lost: trace tests (trace_with_a_program_as_trigger) and the trace proofs',
    "if (post == {{(AW-1){1'b0}}, 1'b1}) frozen <= 1'b1;": 'the last record after a freeze: trace_with_a_program_as_trigger and the trace proofs',
    'if (h_rp_set) rp <= h_ptr;': 'the host moves the read pointer: every test that receives (Chip.poll)',
    "if (hw_wr & (h_addr == ha)) head_v <= 1'b0;": 'the host writes the word a thread has fetched: host_read_while_the_trace_is_busy and the trace proofs',
}

def main(a):
    path = a[0]; src = {}
    pts = collections.defaultdict(lambda: [0, 0]); miss = collections.defaultdict(set); tog = collections.defaultdict(set)
    for l in open(path, errors='replace'):
        if not l.startswith('C '): continue
        f = re.search("\x01f\x02([^\x01']*)", l).group(1); ln = int(re.search("\x01l\x02(\\d+)", l).group(1))
        kind = re.search("\x01page\x02v_([a-z]*)", l).group(1); what = re.search("\x01o\x02([^\x01']*)", l)
        name = os.path.basename(f); hit = int(l.rsplit(' ', 1)[1]) > 0
        if name == 'sys_top.v': continue                                   # the test's own wrapper
        pts[name, kind][0] += hit; pts[name, kind][1] += 1
        if not hit:
            if kind == 'toggle': tog[name].add(re.sub(r'\[\d+\]$', '', what.group(1)) if what else '?')
            else:
                if name not in src: src[name] = open(os.path.join(here, 'src', name)).read().splitlines()
                miss[name].add((ln, src[name][ln - 1].strip()))
    for kind, word in (('line', 'lines'), ('branch', 'branches'), ('toggle', 'signal bits that changed both ways')):
        h = sum(v[0] for k, v in pts.items() if k[1] == kind); n = sum(v[1] for k, v in pts.items() if k[1] == kind)
        print(f'{word}: {h} of {n} ({100 * h / n:.1f} %)   ' + '  '.join(f'{k[0]} {v[0]}/{v[1]}' for k, v in sorted(pts.items()) if k[1] == kind))
    new = []
    for name in sorted(miss):
        for ln, text in sorted(miss[name]):
            why = EXPECTED.get(re.sub(r'\s*//.*', '', text).strip())
            print(f'not reached: {name} line {ln}: {text[:100]}\n      {why or "NOT EXPECTED"}')
            if not why: new.append((name, ln))
    for name in sorted(tog): print(f'bits that never changed in {name}: ' + ' '.join(sorted(tog[name])))
    if '--check' in a and new: sys.exit(f'{len(new)} lines or branches unreached that were reached before: {new}')
if __name__ == '__main__': main(sys.argv[1:])
