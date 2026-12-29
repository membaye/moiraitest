#!/usr/bin/env python3
"""What does each complaint of the power-grid check lie on?

    python3 flow/power_grid.py MACRO.lef power_grid_VPWR.txt [power_grid_VGND.txt ...]

flow/power_grid.tcl asks OpenROAD whether every power shape of the finished layout is connected; where it is
not satisfied it writes boxes.  This reads the memory macro's LEF and the macro positions in src/config.json
and says, for each box, which pins of the macro have metal there on that layer.  It only reads."""
import json, re, sys, collections

def lef_rects(path):
    """[(pin or 'OBS', layer, x1, y1, x2, y2)] and (width, height) of the macro."""
    out = []; pin = None; layer = None; size = None
    for line in open(path):
        t = line.split()
        if not t: continue
        if t[0] == 'SIZE': size = (float(t[1]), float(t[3]))
        elif t[0] == 'PIN': pin = t[1]
        elif t[0] == 'OBS': pin = 'OBS'
        elif t[0] == 'LAYER': layer = t[1]
        elif t[0] == 'RECT' and pin:
            v = [float(x) for x in t[1:] if re.fullmatch(r'-?[0-9.]+', x)][:4]
            if len(v) == 4: out.append((pin, layer, min(v[0], v[2]), min(v[1], v[3]), max(v[0], v[2]), max(v[1], v[3])))
        elif t[0] == 'END' and len(t) > 1 and t[1] == pin: pin = None
    return out, size

def to_macro(box, loc, orient, size):
    """A box of the layout in the macro's own coordinates."""
    x1, y1, x2, y2 = box; W, H = size; x1 -= loc[0]; x2 -= loc[0]; y1 -= loc[1]; y2 -= loc[1]
    if orient in ('FS', 'S'): y1, y2 = H - y2, H - y1
    if orient in ('FN', 'S'): x1, x2 = W - x2, W - x1
    return x1, y1, x2, y2

def main():
    lef, files = sys.argv[1], sys.argv[2:]
    rects, size = lef_rects(lef)
    cfg = json.load(open('src/config.json')); where = {}
    for m in cfg.get('MACROS', {}).values():
        for inst, v in m.get('instances', {}).items(): where[inst] = (v['location'], v.get('orientation', 'N'))
    print(f'POWER GRID: macro {size[0]} x {size[1]} um, {len(rects)} rectangles in its LEF; placed: {where}')
    for f in files:
        try: text = open(f).read()
        except OSError: continue
        boxes = re.findall(r'srcs:\s*inst:(\S+)\s+net:(\S+)\s*\n\s*bbox = \(([-0-9.]+), ([-0-9.]+)\) - \(([-0-9.]+), ([-0-9.]+)\) on Layer (\S+)', text)
        kinds = collections.Counter(re.findall(r'violation type: (.*)', text))
        print(f'POWER GRID: {f}: {dict(kinds)}; {len(boxes)} boxes on a macro')
        seen = collections.Counter(); first = True
        for inst, net, a, b, c, d, layer in boxes:
            if inst not in where: seen['(instance not in MACROS) ' + inst] += 1; continue
            loc, orient = where[inst]; x1, y1, x2, y2 = to_macro((float(a), float(b), float(c), float(d)), loc, orient, size)
            hit = sorted({p for p, l, rx1, ry1, rx2, ry2 in rects if l == layer and rx1 <= x2 and rx2 >= x1 and ry1 <= y2 and ry2 >= y1})
            seen[f'{net} box on {inst} {layer}: over pins {hit or "none"}'] += 1
            if first:
                first = False
                print(f'POWER GRID: first box in the macro\'s coordinates: ({x1:.3f}, {y1:.3f}) - ({x2:.3f}, {y2:.3f}); every {layer} rectangle of the macro in that column:')
                col = sorted((ry1, ry2, rx1, rx2, p) for p, l, rx1, ry1, rx2, ry2 in rects if l == layer and rx1 <= x2 and rx2 >= x1)
                for ry1, ry2, rx1, rx2, p in col[:40]: print(f'POWER GRID:   y {ry1:8.3f} to {ry2:8.3f}  x {rx1:8.3f} to {rx2:8.3f}  {p}')
        for k, n in seen.most_common(12): print(f'POWER GRID: {n} x {k}')
    use = collections.Counter((p, l) for p, l, *_ in rects if p in ('VDD!', 'VDDARRAY!', 'VSS!'))
    print(f'POWER GRID: rectangles of the supply pins by layer: {dict(use)}')

if __name__ == '__main__': main()
