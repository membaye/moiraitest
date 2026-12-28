#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Apply one entry of flow/variants.json to src/config.json, for a layout experiment.
An entry may hold "config" (keys to set), "defines" (added to VERILOG_DEFINES) and "place"
(a new location and orientation for a macro instance).

    python3 flow/variant.py NAME        rewrites src/config.json in the working copy
    python3 flow/variant.py --list      names, one per line
    python3 flow/variant.py --matrix [all | default | NAMES]   names as a JSON list, for a workflow matrix

Meant for CI checkouts: the rewritten file loses its comments, so do not commit it.
"""
import json, os, sys

here = os.path.dirname(os.path.abspath(__file__))
V = json.load(open(os.path.join(here, 'variants.json')))
# What the sweep runs on every push.  NEIGHBOURS are the settings next to the checked-in 14-thread layout
# and the builds beside it: they show how much of its speed is the setting and how much is chance.
# While something else is being tried, the default is that experiment.  28 December: how slowly an output may
# switch.  No limit was set until now, so the cell library's own applied, 2.5 ns, and the slowest paths of
# the routed layouts each start with a small three-input gate that takes 3.7 ns to move a wire across the tile.
NEIGHBOURS = ['m8t14', 't14', 'd56', 'd60', 'hold05', 't16', 't12']
DEFAULT = ['tr15', 'tr10', 'tr07', 'tr10grd', 'tr10fo6', 'tr10m4', 'tr10g2', 'm8t14', 'tns20', 't16tr10', 't16tr07', 't16tr10p8']


def main(a):
    if not a or a[0] == '--list':
        for n, v in V.items(): print(f"{n:8} {v.get('note', '')}")
        return 0
    if a[0] == '--matrix':
        want = [x for x in (a[1] if len(a) > 1 else 'default').replace(',', ' ').split() if x]
        names = list(V) if want == ['all'] else DEFAULT if want in ([], ['default']) else NEIGHBOURS if want == ['neighbours'] else want
        bad = [n for n in names if n not in V]
        if bad: sys.exit(f'unknown variant(s): {" ".join(bad)}; known: {" ".join(V)}')
        print(json.dumps(names)); return 0
    name = a[0]
    if name not in V: sys.exit(f'unknown variant {name}; known: {" ".join(V)}')
    path = os.path.join(here, '..', 'src', 'config.json')
    cfg = json.load(open(path))               # repeated "//" comment keys collapse to one; that is fine here
    cfg.pop('//', None)
    v = V[name]
    cfg.update(v.get('config', {}))
    for inst, where in v.get('place', {}).items():          # move a macro instance, keep its views
        hit = [m for m in cfg.get('MACROS', {}).values() if inst in m.get('instances', {})]
        if not hit: sys.exit(f'variant {name}: no macro instance {inst} in src/config.json')
        hit[0]['instances'][inst] = where
    if v.get('defines'): cfg['VERILOG_DEFINES'] = list(cfg.get('VERILOG_DEFINES', [])) + v['defines']
    json.dump(cfg, open(path, 'w'), indent=2)
    print(f"variant {name}: {v.get('note', '')}")
    for key in sorted(set(v.get('config', {})) | ({'VERILOG_DEFINES'} if v.get('defines') else set())):
        print(f'  {key} = {json.dumps(cfg[key])}')
    for inst, where in v.get('place', {}).items(): print(f'  {inst} at {json.dumps(where)}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
