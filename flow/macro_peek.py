#!/usr/bin/env python3
"""What metal does the memory macro have where the power stripes cross it?

    python3 flow/macro_peek.py MACRO.gds

The stripes that feed the SRAM run over its supply columns on Metal4.  In each VPWR column the macro has a VDD!
pin below, a VDDARRAY! pin above, and 6.6 um between them where its LEF has only a blockage, so the power-grid
check calls the stripe a short there.  The LEF cannot say what is under the blockage; the layout can."""
import sys
import klayout.db as db

ly = db.Layout(); ly.read(sys.argv[1]); top = ly.top_cell(); dbu = ly.dbu
print(f'MACRO: top cell {top.name}, bbox {top.dbbox()}, {ly.layers()} layers')
def um(b): return f'({b.left * dbu:.3f}, {b.bottom * dbu:.3f}) - ({b.right * dbu:.3f}, {b.top * dbu:.3f})'
band = db.Box(int(0 / dbu), int(38.0 / dbu), int(60.0 / dbu), int(46.3 / dbu))        # the gap, across the first columns
gap = db.Box(int(4.26 / dbu), int(39.085 / dbu), int(7.07 / dbu), int(45.205 / dbu))   # the first box of the check
for li in ly.layer_indexes():
    info = ly.get_info(li)
    reg = db.Region(top.begin_shapes_rec_touching(li, band)); reg.merge()
    if reg.is_empty(): continue
    inside = reg & db.Region(gap)
    print(f'MACRO: layer {info.layer}/{info.datatype}: {reg.count()} merged shapes touch the band; inside the first box: {inside.count()} shapes, {inside.area() * dbu * dbu:.2f} um2 of {gap.area() * dbu * dbu:.2f}')
    if info.layer in (50, 30, 67) and info.datatype == 0:
        for k, p in enumerate(sorted(reg.each(), key=lambda p: (p.bbox().left, p.bbox().bottom))):
            if k < 24: print(f'MACRO:   {info.layer}/{info.datatype} piece {um(p.bbox())}, {p.num_points()} corners, {p.area() * dbu * dbu:.1f} um2')
# every VPWR column of the macro: between the top of its VDD! pin and the foot of its VDDARRAY! pin (from the LEF),
# is there any Metal4, or a via down from Metal4, in the macro's own layout?
if len(sys.argv) > 2:
    sys.path.insert(0, 'flow'); import power_grid
    rects, size = power_grid.lef_rects(sys.argv[2])
    low = {(x1, x2): y2 for p, l, x1, y1, x2, y2 in rects if p == 'VDD!' and l == 'Metal4'}
    high = {(x1, x2): y1 for p, l, x1, y1, x2, y2 in rects if p == 'VDDARRAY!' and l == 'Metal4'}
    cols = sorted(set(low) & set(high)); m4 = ly.find_layer(50, 0); v3 = ly.find_layer(49, 0); bad = 0
    for x1, x2 in cols:
        box = db.Box(int(round(x1 / dbu)), int(round(low[x1, x2] / dbu)) + 1, int(round(x2 / dbu)), int(round(high[x1, x2] / dbu)) - 1)
        a4 = (db.Region(top.begin_shapes_rec_touching(m4, box)) & db.Region(box)).area() * dbu * dbu
        a3 = (db.Region(top.begin_shapes_rec_touching(v3, box)) & db.Region(box)).area() * dbu * dbu if v3 is not None else 0
        bad += (a4 > 0) or (a3 > 0)
        if a4 > 0 or a3 > 0: print(f'MACRO: column x {x1} to {x2}: {a4:.2f} um2 of Metal4 and {a3:.2f} um2 of Via3 in the gap')
    print(f'MACRO: {len(cols)} columns have a VDD! pin below and a VDDARRAY! pin above (gap y {min(low.values())} to {max(high.values())}); '
          f'{len(cols) - bad} of them have neither Metal4 nor Via3 of the macro in the gap')
for li in ly.layer_indexes():
    info = ly.get_info(li); n = 0
    it = top.begin_shapes_rec(li)
    while not it.at_end() and n < 6:
        s = it.shape()
        if s.is_text() and ('VDD' in s.text_string or 'VSS' in s.text_string):
            t = s.text.transformed(it.trans()); print(f'MACRO: label {s.text_string!r} on {info.layer}/{info.datatype} at ({t.x * dbu:.2f}, {t.y * dbu:.2f})'); n += 1
        it.next()
