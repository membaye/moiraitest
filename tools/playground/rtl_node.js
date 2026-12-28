// SPDX-License-Identifier: Apache-2.0
// The WebAssembly build of the RTL behind a line protocol on stdin/stdout, so that tools/playground/engine.py
// can drive it from ordinary Python when the page is built and tested.  In the browser the engine calls the
// same functions directly.
const path = process.argv[2];
require(path)().then(m => {
  const rl = require('readline').createInterface({ input: process.stdin });
  const out = [];
  rl.on('line', line => {
    const a = line.split(' '); const n = a.slice(1).map(Number);
    switch (a[0]) {
      case 'r': m._pg_reset(n[0], n[1]); break;
      case 'w': m._pg_word(n[0], n[1]); break;
      case 'm': m._pg_mem(n[0], n[1]); break;
      case 'p': m._pg_spawn(n[0], n[1]); break;
      case 'h': m._pg_host(n[0], n[1]); break;
      case 's': process.stdout.write((m._pg_step(n[0]) >>> 0) + '\n'); break;
      case 'e': {
        const ev = []; const k = m._pg_nev();
        for (let i = 0; i < k; i++) ev.push([m._pg_ev(i, 0) >>> 0, m._pg_ev(i, 1) >>> 0]);
        process.stdout.write(JSON.stringify({ ev, late: m._pg_late(), over: m._pg_over(), lagw: m._pg_lag(0), laga: m._pg_lag(1) }) + '\n'); break;
      }
      case 'q': process.exit(0);
    }
  });
});
