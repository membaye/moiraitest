#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Assemble programs into a Python module the board can import.

    python3 tools/mkimage.py                    writes board/images.py, the programs board/bringup.py uses
    python3 tools/mkimage.py --check            fails if board/images.py is not what the sources give now
    python3 tools/mkimage.py -o my.py name=prog.s,SYM=value,... [more]

The module holds IMAGES = {name: (labels, words)}; board/moirai.py loads one with load_image().
The assembler does not run on the board: MicroPython's regular expressions are a subset.
"""
import os, sys, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from moasm import Asm, chains
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')

# what board/bringup.py needs
BRINGUP = ['echo=board/programs/echo.s', 'pins=board/programs/pins.s', 'wave=board/programs/wave.s',
           'chase=board/programs/chase.s', 'flash=fw/flash.s', 'eeprom=fw/eeprom.s']

def build(specs):
    out = ['# SPDX-License-Identifier: Apache-2.0',
           '# Made by tools/mkimage.py from the sources named below.  Do not edit: change the source and run it again.',
           'IMAGES = {']
    for spec in specs:
        name, rest = spec.split('=', 1); src, *defs = rest.split(',')
        defs = {k: int(v, 0) for k, v in (d.split('=') for d in defs)}
        with open(os.path.join(ROOT, src)) as f: p = Asm(f.read(), defs=defs)
        c = chains(p.words); need = max(x[1] for x in c.values()) + 3
        what = src + ''.join(f', {k}={v}' for k, v in defs.items())
        out.append(f'    # {what}: {len(p.words)} words, alone needs latency >= {need}')
        out.append(f'    {name!r}: ({dict(sorted(p.labels.items(), key=lambda x: x[1]))!r}, (')
        for i in range(0, len(p.words), 8):
            out.append('        ' + ' '.join(f'0x{w:08x},' for w in p.words[i:i + 8]))
        out.append('    )),')
    out.append('}')
    return '\n'.join(out) + '\n'

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('specs', nargs='*'); ap.add_argument('-o'); ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    path = a.o or os.path.join(ROOT, 'board/images.py'); text = build(a.specs or BRINGUP)
    if a.check:
        if open(path).read() != text: sys.exit(f'{path} is out of date: run tools/mkimage.py')
        print(f'{path} is current'); return
    open(path, 'w').write(text); n = len(a.specs or BRINGUP); print(f'{path}: {n} program' + 's' * (n != 1))
if __name__ == '__main__': main()
