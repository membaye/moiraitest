#!/usr/bin/env python3
"""Do the proofs notice a broken chip?

Each entry plants one fault in a copy of the RTL and runs the proof that should catch it.  The proof must no
longer go through: either the solver finds a run from reset that breaks a property (FAIL), or the properties
stop being inductive (reported here as "no proof").  A proof that still passes says less than it seems to.

    python3 formal/planted.py            all faults
    python3 formal/planted.py merge      the ones whose name contains "merge"
"""
import os, re, shutil, subprocess, sys, tempfile

here = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(here, '..', 'src')

# (name, file, text to find, replacement, sby file, task)
FAULTS = [
    ('merge: the last writer wins', 'moirai_core.v',
     "wmerge[2*k +: 2] = (a[2*k +: 2] > b[2*k +: 2]) ? a[2*k +: 2] : b[2*k +: 2];",
     "wmerge[2*k +: 2] = (b[2*k +: 2] != 2'd0) ? b[2*k +: 2] : a[2*k +: 2];", 'core.sby', 'future'),
    ('slot: one cycle further out', 'moirai_core.v',
     "xt[FW-1:0] + cfg_lat[FW-1:0];", "xt[FW-1:0] + cfg_lat[FW-1:0] + 1'b1;", 'core.sby', 'future'),
    ('schedule: the slot in use is not cleared', 'moirai_core.v',
     "if (i[FW-1:0] == now[FW-1:0])  fut[i] <= 48'd0;", "if (1'b0)  fut[i] <= 48'd0;", 'core.sby', 'future'),
    ('pins: high beats low when applied', 'moirai_core.v',
     "2'd3: begin pin_o[i] <= 1'b0; pin_oe[i] <= 1'b1; end", "2'd3: begin pin_o[i] <= 1'b1; pin_oe[i] <= 1'b1; end", 'core.sby', 'future'),
    ('pick: a tie goes to the higher id', 'moirai_core.v',
     "wire r = key[2*g+1] > key[2*g];", "wire r = key[2*g+1] >= key[2*g];", 'core.sby', 'order16'),
    ('pick: ages compared in four bits', 'moirai_core.v',
     "wire [4:0] age = now[4:0] - tm[ID][4:0];", "wire [4:0] age = {1'b0, now[3:0] - tm[ID][3:0]};", 'core.sby', 'order16'),
    ('pick: the thread in D can be picked again', 'moirai_core.v',
     "& ~(dv & dth == k[TW-1:0]);", ";", 'core.sby', 'order16'),
    ('pick, 12 threads: ids dealt to the leaves in plain order', 'moirai_core.v',
     "localparam integer ID = (g + 2*NT - LP) % NT;", "localparam integer ID = g;", 'core.sby', 'order12'),
    ('history: one sample skipped', 'moirai_core.v',
     "for (i = 1; i < HD; i = i + 1) hist[i] <= hist[i-1];",
     "for (i = 1; i < HD; i = i + 1) hist[i] <= (i == 5) ? hist[i-2] : hist[i-1];", 'core.sby', 'past'),
    ('history: read one cycle too far back', 'moirai_core.v',
     "wire [4:0] hidx = (lag > 5'd15) ? 5'd15 : lag;", "wire [4:0] hidx = (lag > 5'd14) ? 5'd15 : lag + 5'd1;", 'core.sby', 'past'),
    ('late flag: nothing said at 31 cycles behind', 'moirai_core.v',
     "if (lag == 5'd31) ev_late <= 1'b1;", "", 'core.sby', 'late'),
    ('late flag: a write exactly at the latency passes', 'moirai_core.v',
     "wire        late  = (lag >= cfg_lat);", "wire        late  = (lag > cfg_lat);", 'core.sby', 'late'),
    ('sync: the oldest change in the window is taken', 'moirai_core.v',
     "for (k = HD-2; k >= 0; k = k - 1)\n      if (k[4:0] >= lag && hist[k][wpin] != hist[k+1][wpin])",
     "for (k = 0; k < HD-1; k = k + 1)\n      if (k[4:0] >= lag && hist[k][wpin] != hist[k+1][wpin])", 'core.sby', 'sync'),
    ('sync: a change after the thread\'s own time counts', 'moirai_core.v',
     "if (k[4:0] >= lag && hist[k][wpin] != hist[k+1][wpin])", "if (k[4:0] + 5'd1 >= lag && hist[k][wpin] != hist[k+1][wpin])", 'core.sby', 'sync'),
    ('sync: the window is a cycle too long', 'moirai_core.v', "({2'b0, sk} < slim)", "({2'b0, sk} <= slim)", 'core.sby', 'sync'),
    ('sync: one bit after an edge, not one and a half', 'moirai_core.v',
     "wire [16:0] sadv = {1'b0, dreg} + {2'b0, dreg[15:1]};", "wire [16:0] sadv = {1'b0, dreg};", 'core.sby', 'sync'),
    ('sync: the pin field of a wait is followed', 'moirai_core.v',
     "wire [4:0] wpin = sync ? pa : aa[4:0] ^ pinx[xf];", "wire [4:0] wpin = aa[4:0] ^ pinx[xf];", 'core.sby', 'sync'),
    ('sync: a thread far behind is put to sleep', 'moirai_core.v', "sin ? (sadv <= {13'd0, sk}) :", "sin ? 1'b0 :", 'core.sby', 'sync'),
    ('sync: the scaled bit time is ignored for the half', 'moirai_core.v',
     "wire [16:0] sadv = {1'b0, dreg} + {2'b0, dreg[15:1]};", "wire [16:0] sadv = {1'b0, dreg} + {2'b0, vb[15:1]};", 'core.sby', 'sync'),
    ('late flag: a sync window past the history passes', 'moirai_core.v', "if (slate) ev_late <= 1'b1;", "", 'core.sby', 'late'),
    ('late flag: a sync window one cycle past the history passes', 'moirai_core.v', "(slim > 6'd16)", "(slim > 6'd17)", 'core.sby', 'late'),
    ('pin 26 watches pins 1 and 2', 'moirai_core.v',
     "~(pin_i[3] | pin_i[2] | hist[0][3] | hist[0][2])", "~(pin_i[2] | pin_i[1] | hist[0][2] | hist[0][1])", 'core.sby', 'sync'),
    ('pin 24 is high after a single cycle of both low', 'moirai_core.v',
     "~(pin_i[1] | pin_i[0] | hist[0][1] | hist[0][0])", "~(pin_i[1] | pin_i[0])", 'core.sby', 'sync'),
    ('fifo: full one byte early is ignored', 'moirai_fifo.v',
     "if (push & ~full) begin", "if (push) begin", 'fifo.sby', 'prove'),
    ('fifo: pop moves the write pointer', 'moirai_fifo.v',
     "if (pop & ne) rp <= rp + 1'b1;", "if (pop & ne) begin rp <= rp + 1'b1; wp <= wp + 1'b1; end", 'fifo.sby', 'prove'),
]


def run(sbyf, task, srcdir, work):
    t = open(os.path.join(here, sbyf)).read().replace('../src/', srcdir.rstrip('/') + '/')
    t = re.sub(r'^(\w+\.vh)$', lambda m: os.path.join(here, m.group(1)), t, flags=re.M)
    p = os.path.join(work, sbyf)
    open(p, 'w').write(t)
    r = subprocess.run(['sby', '-f', p, task], cwd=work, capture_output=True, text=True)
    m = re.findall(r'DONE \((\w+)', r.stdout)
    return m[-1] if m else 'ERROR'


def main():
    want = sys.argv[1:]
    missed = 0
    for name, f, a, b, sbyf, task in FAULTS:
        if want and not any(w in name for w in want): continue
        work = tempfile.mkdtemp(prefix='planted_')
        try:
            d = os.path.join(work, 'src'); shutil.copytree(src, d)
            t = open(os.path.join(d, f)).read()
            if t.count(a) != 1:
                print(f'STALE   {name}: the text to change occurs {t.count(a)} times in {f}'); missed += 1; continue
            open(os.path.join(d, f), 'w').write(t.replace(a, b))
            res = run(sbyf, task, d, work)
            ok = res in ('FAIL', 'UNKNOWN')          # a counterexample from reset, or the induction no longer holds
            missed += not ok
            print(f"{'caught ' if ok else 'MISSED '} {name}  ({sbyf[:-4]} {task}: {'no proof' if res == 'UNKNOWN' else res})", flush=True)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    print(f'{missed} not caught' if missed else 'every planted fault was caught')
    return 1 if missed else 0


if __name__ == '__main__':
    sys.exit(main())
