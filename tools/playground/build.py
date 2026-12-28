#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Builds docs/playground/index.html: one page that holds the project's tools as they stand (assembler, compiler,
reference model, the engine of this directory), the chip's RTL as WebAssembly, the examples, and what each
example did when the page was built.

    python3 tools/playground/build.py             needs verilator, emscripten (em++) and node

The page loads Python (Pyodide) from a CDN when it is opened; everything else is inside it.
"""
import json, os, subprocess, sys

here = os.path.dirname(os.path.abspath(__file__)); root = os.path.abspath(os.path.join(here, '..', '..'))
sys.path.insert(0, os.path.join(root, 'tools')); sys.path.insert(0, here)
import engine, examples

FILES = ['tools/moasm.py', 'tools/golden.py', 'tools/mosv.py', 'tools/svcheck.py', 'tools/devices.py', 'tools/playground/engine.py']


def main():
    js = os.path.join(os.environ.get('TMPDIR', '/tmp'), 'moirai_rtl.js')
    subprocess.run(['sh', os.path.join(here, 'build_rtl.sh'), js], check=True, stdout=subprocess.DEVNULL)
    ex = examples.load(root)
    rtl = engine.NodeRtl(js); built = {}
    for e in ex:
        r = engine.run(e['src'], e['lang'], e['setup'], rtl)
        if not r['ok']: sys.exit(f"example {e['id']}: {r['error']}")
        if r['check'] and not (r['check']['same'] and not r['lag']['late']): sys.exit(f"example {e['id']}: {r['check']} {r['lag']}")
        built[e['id']] = r
        print(f"{e['id']:8s} RTL = model over {r['check']['cycles']} cycles, {r['check']['instructions']} instructions; worst lag {r['lag']['write']} (pin write), {r['lag']['any']} (any)")
    rtl.close()
    tools = dict(files={os.path.basename(f): open(os.path.join(root, f)).read() for f in FILES},
                 help=engine.__doc__.split('The setup is a few lines of text:')[1].strip('\n'))
    emb = lambda x: json.dumps(x, separators=(',', ':')).replace('</', '<\\/')
    page = open(os.path.join(here, 'page.html')).read()
    for mark, text in (('/*TOOLS*/', emb(tools)), ('/*EXAMPLES*/', emb(ex)), ('/*BUILT*/', emb(built)),
                       ('/*RTLJS*/', open(js).read().replace('</script', '<\\/script'))):
        assert page.count(mark) == 1, mark
        page = page.replace(mark, text)
    out = os.path.join(root, 'docs', 'playground'); os.makedirs(out, exist_ok=True)
    open(os.path.join(out, 'index.html'), 'w').write(page)
    print(f'docs/playground/index.html: {len(page) // 1024} KB')


if __name__ == '__main__':
    main()
