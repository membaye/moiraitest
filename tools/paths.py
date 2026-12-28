#!/usr/bin/env python3
"""Where the routed layout loses its time.

Reads the setup-path reports of the last static timing step of a LibreLane run and the final netlist, gives
every register its RTL name, and prints for each corner which registers the slow paths end at and start
from, how much of the worst paths is cells, wires and buffers, and a compact dump of all reported paths
(gzip, base64) that can be cut out of a CI log and studied offline:

    python3 tools/paths.py runs/wokwi                 # summary and dump
    python3 tools/paths.py --read ci.log              # decode the dump from a log, print the summary

It never fails the job it runs in.
"""
import base64, collections, glob, gzip, json, os, re, sys

PIN = re.compile(r'(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+[\^v]\s+(\S+)\s+\((\w+)\)\s*$')
LEAD = re.compile(r'^\s*(\d+)\s+(\d+\.\d+)\s')
NET = re.compile(r'^\s*(?:(\d+)\s+(\d+\.\d+)\s+)?(\S+)\s+\(net\)\s*$')


def short(cell):
    return re.sub(r'^sg13cmos5l_|^sg13g2_', '', cell)


def qnames(run):
    """instance -> name of the net on its Q pin, from the newest netlist of the run."""
    fs = glob.glob(os.path.join(run, 'final', 'nl', '*.v')) + glob.glob(os.path.join(run, 'final', 'pnl', '*.v'))
    if not fs:
        fs = sorted(glob.glob(os.path.join(run, '*', '*.nl.v')), key=os.path.getmtime)[-1:]
    q = {}
    for f in fs[:1]:
        v = open(f, errors='replace').read()
        for m in re.finditer(r'\b(?:sg13cmos5l|sg13g2)_\w*df\w*\s+(\S+)\s*\((.*?)\);', v, re.S):
            mq = re.search(r'\.Q(?:_N)?\(\s*(.*?)\s*\)', m.group(2), re.S)
            if mq:
                q[m.group(1).lstrip('\\')] = re.sub(r'\s|\\', '', mq.group(1))
    return q


def parse(text, cap=6000):
    """[(start, end, slack, [(cell, pin, fanout, cell delay, wire delay into it)])]"""
    out = []
    for blk in text.split('Startpoint: ')[1:cap + 1]:
        sp = blk.split()[0]
        me = re.search(r'Endpoint: (\S+)', blk)
        ms = re.search(r'(-?\d+\.\d+)\s+slack', blk)
        if not me or not ms:
            continue
        body = blk.split('data arrival time')[0]
        stages, wire, fan, started = [], 0.0, None, False
        for line in body.split('\n'):
            n = NET.match(line)
            if n:
                if n.group(1) and stages:
                    stages[-1][2] = int(n.group(1))
                continue
            p = PIN.search(line)
            if not p:
                continue
            d, pin, cell = float(p.group(1)), p.group(3), p.group(4)
            inst, _, pname = pin.rpartition('/')
            is_out = bool(LEAD.match(line)) or pname in ('Q', 'Q_N', 'X', 'Y', 'Z') or pname.startswith('A_DOUT')
            if not started:
                if inst.lstrip('\\') != sp.lstrip('\\'):
                    continue                      # the clock tree before the launching register
                started = True
            if is_out:
                lm = LEAD.match(line)
                stages.append([short(cell), pname, int(lm.group(1)) if lm else 0, d, wire])
                wire = 0.0
            else:
                wire = d
        out.append((sp.lstrip('\\'), me.group(1).lstrip('\\'), float(ms.group(1)), stages))
    return out


def stem(name, q):
    s = q.get(name, name)
    return re.sub(r'\[\d+\]', '[]', s)[:44]


def is_buf(cell):
    return bool(re.match(r'(clk)?buf|dlygate|inv_(8|16)', cell)) or cell.startswith('buf')


def summary(corner, paths, q, period=None):
    o = [f'### Setup paths at `{corner}`: {len(paths)} reported, worst slack {min(p[2] for p in paths):+.2f} ns, '
         f'{sum(1 for p in paths if p[2] < 0)} below zero', '']
    for title, idx in (('end at', 1), ('start from', 0)):
        g = collections.defaultdict(lambda: [0, 0, 99.0])
        for p in paths:
            a = g[stem(p[idx], q)]
            a[0] += 1; a[1] += p[2] < 0; a[2] = min(a[2], p[2])
        o += [f'| paths that {title} | reported | below zero | worst slack ns |', '|---|---|---|---|']
        o += [f'| `{k}` | {v[0]} | {v[1]} | {v[2]:+.2f} |' for k, v in sorted(g.items(), key=lambda kv: kv[1][2])[:22]] + ['']
    g = collections.defaultdict(lambda: [0, 99.0, None])
    for p in paths:
        a = g[(stem(p[0], q), stem(p[1], q))]
        a[0] += 1
        if p[2] < a[1]:
            a[1], a[2] = p[2], p
    o += ['| from | to | paths | worst slack | stages | of them buffers | cell ns | of it buffers | wire ns | largest fanouts |',
          '|---|---|---|---|---|---|---|---|---|---|']
    worst = sorted(g.items(), key=lambda kv: kv[1][1])[:16]
    for (a, b), (n, sl, p) in worst:
        st = p[3]
        bufs = [s for s in st if is_buf(s[0])]
        fo = sorted((s[2] for s in st), reverse=True)[:3]
        o.append(f'| `{a}` | `{b}` | {n} | {sl:+.2f} | {len(st)} | {len(bufs)} | {sum(s[3] for s in st):.2f} | '
                 f'{sum(s[3] for s in bufs):.2f} | {sum(s[4] for s in st):.2f} | {fo} |')
    o.append('')
    for (a, b), (n, sl, p) in worst[:4]:
        o += [f'`{a}` to `{b}`, slack {sl:+.2f}:', '', '```']
        o += ['  '.join(f'{s[0]}/{s[1]}:{s[2]}:{s[3]:.2f}+{s[4]:.2f}' for s in p[3][i:i + 6]) for i in range(0, len(p[3]), 6)]
        o += ['```', '(cell/pin : fanout : cell delay + wire delay to the next cell)', '']
    return o


def dump(corner, paths, q):
    cells = sorted({s[0] for p in paths for s in p[3]})
    ci = {c: i for i, c in enumerate(cells)}
    rec = dict(corner=corner, cells=cells,
               paths=[[q.get(p[0], p[0]), q.get(p[1], p[1]), p[2], [[ci[s[0]], s[1], s[2], s[3], s[4]] for s in p[3]]] for p in paths])
    b = base64.b64encode(gzip.compress(json.dumps(rec, separators=(',', ':')).encode(), 9)).decode()
    return [f'PATHS64 {corner} {len(b)}'] + [f'P64:{b[i:i + 160]}' for i in range(0, len(b), 160)] + ['PATHS64 end']


def read_log(path):
    """Decode the dumps printed into a CI log: {corner: (paths, {})}."""
    res, cur = {}, None
    for line in open(path, errors='replace'):
        line = re.sub(r'^\S+Z ', '', line.rstrip('\n'))
        m = re.match(r'PATHS64 (\S+) (\d+)$', line)
        if m:
            cur = [m.group(1), []]
        elif line == 'PATHS64 end' and cur:
            j = json.loads(gzip.decompress(base64.b64decode(''.join(cur[1]))))
            res[cur[0]] = [(p[0], p[1], p[2], [[j['cells'][s[0]]] + s[1:] for s in p[3]]) for p in j['paths']]
            cur = None
        elif cur and line.startswith('P64:'):
            cur[1].append(line[4:])
    return res


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == '--read':
        for corner, paths in read_log(sys.argv[2]).items():
            print('\n'.join(summary(corner, paths, {})))
        return
    run = sys.argv[1] if len(sys.argv) > 1 else 'runs/wokwi'
    steps = sorted(glob.glob(os.path.join(run, '*-openroad-sta*pnr*')), key=lambda d: int(os.path.basename(d).split('-')[0]))
    if not steps:
        print('No static timing step found.'); return
    d = steps[-1]
    print(f'## Timing paths of `{os.path.basename(d)}`\n')
    for root, _, files in sorted(os.walk(d)):
        big = [f'{f} {os.path.getsize(os.path.join(root, f)) >> 10}k' for f in sorted(files) if f.endswith('.rpt')]
        if big:
            print(f'`{os.path.relpath(root, d)}`: ' + ', '.join(big))
    print()
    q = qnames(run)
    print(f'{len(q)} registers named from the netlist.\n')
    dumps = []
    for corner in sorted(os.listdir(d)):
        fs = [f for f in glob.glob(os.path.join(d, corner, 'max*.rpt')) if os.path.getsize(f) > 2000]
        if not fs or not corner.startswith('nom_'):
            continue
        paths = parse(open(max(fs, key=os.path.getsize), errors='replace').read())
        if not paths:
            continue
        print('\n'.join(summary(corner, paths, q)))
        if 'slow' in corner or 'typ' in corner:
            dumps += dump(corner, paths[:5000 if 'slow' in corner else 1500], q)
    print('::group::Path dump (tools/paths.py --read <this log>)')
    print('\n'.join(dumps))
    print('::endgroup::')


if __name__ == '__main__':
    try:
        main()
    except Exception as e:                                   # a report must not break the build
        print(f'paths.py: {type(e).__name__}: {e}')
