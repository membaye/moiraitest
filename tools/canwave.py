#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Draw docs/img/can_arbitration.svg from a recording of the test can_three_nodes:

    cd test && CANWAVE=/tmp/canwave.txt COCOTB_TEST_FILTER=can_three make
    python3 tools/canwave.py /tmp/canwave.txt docs/img/can_arbitration.svg

Each line of the recording is one clock cycle: cycle, the three pins as the chip drives them, the outside sender,
the bus.  Nothing is drawn that is not in it."""
import sys

BIT = 120; INK, SOFT, GRID, LINE, SURF = '#191919', '#666666', '#e4e4e4', '#257de0', '#ffffff'
FONT = 'font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif"'

def main(src, dst):
    rows = [tuple(map(int, l.split())) for l in open(src)]
    cyc = [r[0] for r in rows]; a = [r[1] & 1 for r in rows]; b = [r[1] >> 1 & 1 for r in rows]; c = [r[1] >> 2 & 1 for r in rows]
    ext = [r[2] for r in rows]; bus = [r[3] for r in rows]
    both = next(i for i in range(len(rows)) if not a[i] and not b[i])          # A and B start in the same cycle
    drop = next(i for i in range(both, len(rows)) if a[i] and not b[i] and all(a[i:i + 6 * BIT]))   # A lets go for good
    W, L, R = 960, 168, 20; out = []
    T = lambda s, x, y, fill=INK, size=12, anchor='start', weight='400': out.append(
        f'<text x="{x:.1f}" y="{y:.1f}" fill="{fill}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" {FONT}>{s}</text>')
    def trace(v, i0, i1, x0, px, y, h, color, width=2):
        pts = []; last = None
        for i in range(i0, i1):
            x = x0 + (i - i0) * px; yy = y if v[i] else y + h
            if last is not None and yy != last: pts.append(f'{x:.1f},{last:.1f}')
            pts.append(f'{x:.1f},{yy:.1f}'); last = yy
        keep = [pts[0]] + [p for k, p in enumerate(pts[1:-1], 1) if p.split(',')[1] != pts[k - 1].split(',')[1] or p.split(',')[1] != pts[k + 1].split(',')[1]] + [pts[-1]]
        out.append(f'<polyline points="{" ".join(keep)}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round"/>')
    # ---- the arbitration, bit by bit
    nb = 15; i0 = both - BIT // 2; i1 = i0 + nb * BIT; px = (W - L - R) / (i1 - i0); y0 = 74
    T('Two transmitters on one chip start a CAN frame in the same clock cycle', 20, 26, size=15, weight='600')
    T('Pins as the chip drives them, one point per clock cycle (120 to a bit). Low is dominant.', 20, 46, SOFT)
    ida, idb = 0x65A, 0x659; names = ['start'] + [f'id{k}' for k in range(10, -1, -1)] + ['', '']
    for k in range(nb):
        x = L + (BIT // 2 + k * BIT) * px
        out.append(f'<line x1="{x:.1f}" y1="{y0 - 6}" x2="{x:.1f}" y2="{y0 + 4 * 52 - 14}" stroke="{GRID}" stroke-width="1"/>')
        if k < len(names) - 1: T(names[k], x + BIT * px / 2, y0 - 12, SOFT, 11, 'middle')
    lanes = [('node A, identifier 0x65A', a, ida), ('node B, identifier 0x659', b, idb), ('node C, the receiver', c, None), ('the bus', bus, None)]
    for n, (name, v, ident) in enumerate(lanes):
        y = y0 + n * 52; T(name, 20, y + 20, INK, 12, weight='600' if name == 'the bus' else '400')
        trace(v, i0, i1, L, px, y + 8, 24, INK if name == 'the bus' else LINE)
        if ident is not None:                                   # the bits each node means to send
            for k in range(12):
                bitv = 0 if k == 0 else ident >> (11 - k) & 1
                if n == 0 and cyc[both] + k * BIT > cyc[drop]: break
                T(str(bitv), L + (BIT // 2 + k * BIT + BIT / 2) * px, y + 4, SOFT, 11, 'middle')
    xd = L + (drop - i0) * px; kd = (drop - both) // BIT
    out.append(f'<line x1="{xd:.1f}" y1="{y0 + 2}" x2="{xd:.1f}" y2="{y0 + 4 * 52 - 14}" stroke="{INK}" stroke-width="1" stroke-dasharray="3 3"/>')
    T(f'A sends 1 in {names[kd]}, reads 0 on the bus, and stops.', xd - 8, y0 + 2 * 52 + 22, INK, 12, 'end')
    T('B never notices. A sends its frame again when the bus is free.', xd - 8, y0 + 2 * 52 + 38, INK, 12, 'end')
    # ---- the whole exchange: who pulls the bus low, column by column
    y1 = y0 + 4 * 52 + 44; j0 = next(i for i in range(len(rows)) if not ext[i]) - 4 * BIT; j1 = len(rows); npx = W - L - R
    T('The whole exchange: who is pulling the bus low', 20, y1 - 16, size=13, weight='600')
    who = [('a frame from outside (0x7A5)', [1 - e for e in ext]), ('node A', [1 - x for x in a]), ('node B', [1 - x for x in b]), ('node C acknowledges', [1 - x for x in c])]
    for n, (name, v) in enumerate(who):
        y = y1 + n * 26; T(name, 20, y + 12, INK, 12)
        out.append(f'<line x1="{L}" y1="{y + 16}" x2="{W - R}" y2="{y + 16}" stroke="{GRID}" stroke-width="1"/>')
        run = None
        for p in range(npx + 1):
            lo = j0 + p * (j1 - j0) // npx; hi = j0 + (p + 1) * (j1 - j0) // npx
            on = p < npx and any(v[lo:hi])
            if on and run is None: run = p
            if not on and run is not None:
                out.append(f'<rect x="{L + run}" y="{y + 2}" width="{max(p - run, 2)}" height="12" rx="2" fill="{LINE}"/>'); run = None
    ya = y1 + 4 * 26 + 6
    for i, s in ((both, 'A and B start together'), (drop, ''), (next(k for k in range(drop + 8 * BIT, len(rows)) if not a[k]), 'A again, alone')):
        x = L + (i - j0) * npx / (j1 - j0)
        if s: out.append(f'<line x1="{x:.1f}" y1="{y1}" x2="{x:.1f}" y2="{ya + 4}" stroke="{INK}" stroke-width="1" stroke-dasharray="3 3"/>'); T(s, x + 5, ya + 14, INK, 11)
    ms = (cyc[j1 - 1] - cyc[j0]) / 60e3
    T(f'{ms:.1f} ms at 60 MHz, 500 kbit/s. From the test can_three_nodes on the RTL; the outside frame and the check of every frame are tools/devices.py.', 20, ya + 40, SOFT, 11)
    H = ya + 54
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" '
           f'aria-label="CAN arbitration between two nodes on one chip">\n<rect width="{W}" height="{H}" fill="{SURF}"/>\n' + '\n'.join(out) + '\n</svg>\n')
    open(dst, 'w').write(svg); print(dst, len(svg), 'bytes; A drops out in', names[kd])

if __name__ == '__main__': main(*sys.argv[1:3])
