#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Draw docs/img/architecture.svg and docs/img/floorplan.svg.

    python3 tools/diagrams.py docs/img

The floorplan is to scale, from the die size and the macro positions in src/config.json."""
import json, os, sys

INK, SOFT, GRID, BLUE, PALE, SURF = '#191919', '#666666', '#d9d9d9', '#257de0', '#eaf2fd', '#ffffff'
FONT = 'font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif"'

class Svg:
    def __init__(s, w, h, label):
        s.w, s.h, s.label, s.o = w, h, label, [
            '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker></defs>']
    def text(s, t, x, y, size=12, fill=INK, anchor='middle', weight='400'):
        s.o.append(f'<text x="{x:.1f}" y="{y:.1f}" fill="{fill}" font-size="{size}" text-anchor="{anchor}" font-weight="{weight}" {FONT}>{t}</text>')
    def box(s, x, y, w, h, title, lines=(), fill=SURF, stroke=INK, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ''
        s.o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.5"{d}/>')
        n = len(lines); y0 = y + h / 2 - (n * 15) / 2 + 5
        s.text(title, x + w / 2, y0, 13, weight='600')
        for k, l in enumerate(lines): s.text(l, x + w / 2, y0 + 16 * (k + 1), 11, SOFT)
    def arrow(s, pts, both=False, label=None, lx=0, ly=0, anchor='middle'):
        p = ' '.join(f'{x},{y}' for x, y in pts)
        s.o.append(f'<polyline points="{p}" fill="none" stroke="{INK}" stroke-width="1.5" marker-end="url(#a)"' + (' marker-start="url(#a)"' if both else '') + '/>')
        if label: s.text(label, lx, ly, 11, SOFT, anchor)
    def save(s, path):
        open(path, 'w').write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s.w} {s.h}" width="{s.w}" height="{s.h}" role="img" aria-label="{s.label}">\n'
                              f'<rect width="{s.w}" height="{s.h}" fill="{SURF}"/>\n' + '\n'.join(s.o) + '\n</svg>\n')
        print(path)

def architecture(path):
    g = Svg(1090, 590, 'Block diagram of Moirai')
    g.text('Moirai: fourteen threads, one processor, and pins that reach 16 cycles into the past and the future', 20, 28, 15, anchor='start', weight='600')
    # left: the host side
    g.box(24, 60, 186, 64, 'host port', ['SPI on 4 pins, and an interrupt:', 'load, start, kill, read the trace'])
    g.box(24, 196, 186, 64, 'program memory', ['SRAM, 512 instructions', 'of 32 bits'], PALE)
    g.box(24, 332, 186, 64, 'host FIFOs', ['4 channels, bytes from', 'the host to threads'])
    # centre: the machine
    g.box(300, 60, 350, 64, 'threads x 14', ['state, pc, own time, loop count, frame, ancestors'])
    g.o.append(f'<rect x="300" y="176" width="350" height="104" rx="6" fill="none" stroke="{INK}" stroke-width="1.5"/>')
    g.text('one processor, three stages', 475, 194, 11, SOFT)
    g.box(312, 204, 104, 62, 'F', ['pick the oldest', 'ready thread'])
    g.box(423, 204, 104, 62, 'D', ['peek: where', 'does it go next?'])
    g.box(534, 204, 104, 62, 'X', ['effect and', 'time advance'])
    g.box(300, 332, 270, 64, 'frames x 4', ['8 registers; bit engine: CRC,', 'run length, NRZI, pin offset'])
    g.box(300, 470, 350, 74, 'trace and data memory', ['SRAM, 512 words: time-stamped records of pins,', 'threads and received bytes; 16-bit data for threads'], PALE)
    # right: the pins
    g.box(830, 132, 220, 64, 'the past', ['every pin, each of', 'the last 16 cycles'])
    g.box(830, 236, 220, 64, 'the future', ['schedule: 16 slots x 24 pins,', 'merged by level, applied on time'])
    g.box(830, 400, 220, 74, 'pins', ['8 both ways, 5 in, 6 out', '+ 4 wires inside the chip'], dash='5 4')
    # host side
    g.arrow([(117, 124), (117, 196)], label='load', lx=124, ly=164, anchor='start')
    g.arrow([(210, 92), (300, 92)], label='start, kill', lx=255, ly=86)
    g.arrow([(24, 108), (16, 108), (16, 364), (24, 364)])
    g.arrow([(210, 228), (300, 228)], both=True); g.text('address,', 255, 208, 11, SOFT); g.text('instruction', 255, 221, 11, SOFT)
    g.arrow([(210, 348), (268, 348), (268, 262), (300, 262)], label='pop', lx=274, ly=312, anchor='start')
    g.arrow([(24, 92), (8, 92), (8, 507), (300, 507)], both=True, label='read, write', lx=150, ly=500)
    # the machine
    g.arrow([(475, 124), (475, 176)], both=True, label='who is ready; new time and state', lx=484, ly=154, anchor='start')
    g.arrow([(435, 280), (435, 332)], both=True, label='registers', lx=443, ly=311, anchor='start')
    g.arrow([(610, 280), (610, 470)], both=True, label='records out; data in and out', lx=618, ly=440, anchor='start')
    # the pins
    g.arrow([(830, 190), (650, 190)]); g.text('a pin as it was at the thread\'s time', 740, 183, 11, SOFT)
    g.arrow([(650, 262), (830, 262)]); g.text('a write, for time + LAT', 740, 255, 11, SOFT)
    g.arrow([(940, 300), (940, 400)], label='on time', lx=948, ly=354, anchor='start')
    g.arrow([(1050, 437), (1072, 437), (1072, 164), (1050, 164)], label='', lx=0, ly=0)
    g.text('2 flip-', 1068, 330, 11, SOFT, 'end'); g.text('flops', 1068, 343, 11, SOFT, 'end')
    g.arrow([(940, 474), (940, 525), (650, 525)], label='edges on pins, changes in what is driven', lx=795, ly=541)
    g.text('Shaded: SRAM macros. Everything else is standard cells: 4,124 flip-flops and about 30,000 gates.', 20, 578, 11, SOFT, 'start')
    g.save(path)

def floorplan(path, cfg):
    c = json.load(open(cfg)); S = 0.5; DW, DH = 1724.0, 711.0; mw, mh = 416.64, 191.34
    X0, Y0 = 40, 70; g = Svg(int(DW * S) + 80, int(DH * S) + 190, 'Floorplan of Moirai, to scale')
    Y = lambda y: Y0 + (DH - y) * S; Xc = lambda x: X0 + x * S
    g.text('Floorplan, to scale: 1,724 x 711 um, eight by four Tiny Tapeout tiles', 20, 28, 15, anchor='start', weight='600')
    g.text('Positions from src/config.json. The standard cells are placed by the tool, not by hand.', 20, 48, 12, SOFT, 'start')
    g.o.append(f'<rect x="{X0}" y="{Y0}" width="{DW * S}" height="{DH * S}" fill="{SURF}" stroke="{INK}" stroke-width="1.5"/>')
    for k in range(1, 8): g.o.append(f'<line x1="{Xc(DW * k / 8):.1f}" y1="{Y0}" x2="{Xc(DW * k / 8):.1f}" y2="{Y0 + DH * S}" stroke="{GRID}" stroke-width="1" stroke-dasharray="2 4"/>')
    for k in range(1, 4): g.o.append(f'<line x1="{X0}" y1="{Y(DH * k / 4):.1f}" x2="{X0 + DW * S}" y2="{Y(DH * k / 4):.1f}" stroke="{GRID}" stroke-width="1" stroke-dasharray="2 4"/>')
    names = {'imem.sram': ('program memory', '512 x 32 SRAM'), 'dmem.sram': ('trace and data memory', '512 x 32 SRAM')}
    for inst, m in c['MACROS'].items():
        for iname, pl in m['instances'].items():
            x, y = pl['location']; t = names.get(iname, (iname, ''))
            g.o.append(f'<rect x="{Xc(x):.1f}" y="{Y(y + mh):.1f}" width="{mw * S:.1f}" height="{mh * S:.1f}" fill="{PALE}" stroke="{BLUE}" stroke-width="1.5"/>')
            g.o.append(f'<line x1="{Xc(x):.1f}" y1="{Y(y + mh):.1f}" x2="{Xc(x + mw):.1f}" y2="{Y(y + mh):.1f}" stroke="{BLUE}" stroke-width="4"/>')
            g.text(t[0], Xc(x + mw / 2), Y(y + mh / 2) - 4, 13, weight='600'); g.text(t[1] + ', 417 x 191 um', Xc(x + mw / 2), Y(y + mh / 2) + 14, 11, SOFT)
            g.text('pins on this edge', Xc(x + mw / 2), Y(y + mh) - 8, 11, SOFT)
    g.text('standard cells', Xc(DW / 2), Y(470), 14, weight='600')
    g.text('35,687 cells after buffering: threads, processor, frames, pin history and schedule, trace logic, host port', Xc(DW / 2), Y(470) + 18, 11, SOFT)
    g.text('half of the area outside the memories is cells; the rest is room for wires', Xc(DW / 2), Y(470) + 34, 11, SOFT)
    xs = sorted(pl['location'][0] for m in c['MACROS'].values() for pl in m['instances'].values())
    ya = Y(96); xa, xb = Xc(xs[0] + mw), Xc(xs[1])
    g.arrow([(xa + 3, ya), (xb - 3, ya)], both=True); g.text(f'{xs[1] - xs[0] - mw:.0f} um', (xa + xb) / 2, ya - 6, 11, SOFT)
    yb = Y0 + DH * S + 16
    g.arrow([(X0, yb), (X0 + DW * S, yb)], both=True); g.text('1,724 um', X0 + DW * S / 2, yb + 16, 11, SOFT)
    notes = ['Signals use three metal layers (Metal2 to Metal4); only Metal3 runs horizontally.',
             'Over a memory Metal3 is blocked and Metal4 carries its power straps, so no signal may cross one: with the memories',
             'stacked, the logic between them choked on that and eight layouts failed. Side by side on the bottom edge, with their',
             'pins facing the logic, every wire to a memory goes straight up into the cells. Dotted lines: the 8 x 4 tiles.']
    for k, n in enumerate(notes): g.text(n, 20, yb + 44 + 16 * k, 11.5, INK if k == 0 else SOFT, 'start')
    g.save(path)

if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else 'docs/img'; root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
    architecture(os.path.join(out, 'architecture.svg')); floorplan(os.path.join(out, 'floorplan.svg'), os.path.join(root, 'src', 'config.json'))
