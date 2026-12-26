#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""svtest: every program in sv/, compiled and compared with Icarus Verilog (tools/svcheck.py).

    python3 tools/svtest.py
"""
import os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import svcheck
SV = os.path.join(HERE, '..', 'sv')

def uart_stream(data, bit, t0=700, gap=1500):
    """Pin changes of 8N1 frames, one clock cycle per unit."""
    ev = [(0, 1)]; t = t0
    for byte in data:
        for b in [0] + [byte >> i & 1 for i in range(8)] + [1]: ev.append((t, b)); t += bit
        t += gap
    return ev, t

def cases():
    R = random.Random(2026)
    ev, t = uart_stream([0xa7, 0x3c, 0x00, 0xff, 0x55], 523)            # a sender 0.4 % slow
    yield 'uart', 'five bytes each way', dict(cycles=t + 2000, host={'0': [0x55, 0xa3, 0, 0xff, 0x80]}, pins={'rx': ev})
    ev, t = uart_stream([0x12, 0x34], 521); ev.insert(12, (ev[11][0] + 200, 0))   # a glitch in a stop bit
    yield 'uart', 'a broken stop bit', dict(cycles=t + 2000, host={'0': []}, pins={'rx': sorted(ev)})
    ev = [(0, 0)]; t = 3
    while t < 9000: ev.append((t, R.randint(0, 1))); t += R.randint(1, 40)
    yield 'spi', 'three transfers', dict(cycles=9000, host={'0': [3, 0xa5, 0x3c, 0xff, 1, 0x00, 2, 0x12, 0x34]}, pins={'miso': ev})
    ev = [(0, 0)]; t = 50
    for _ in range(12): ev += [(t, 1), (t + R.choice([1, 2, 9, 100, 777, 4000]), 0)]; t = ev[-1][0] + R.randint(1, 900)
    yield 'width', 'twelve pulses', dict(cycles=t + 500, pins={'sig': ev})
    for bit, name in ((523, '115200'), (1045, '57600'), (3120, '19200'), (6260, '9600')):
        ev, t = uart_stream([R.randrange(256) for _ in range(10)], bit, gap=bit * 3)
        yield 'autobaud', f'a line at {name} baud', dict(cycles=t + 2000, pins={'rx': ev})

def main():
    bad = 0
    for name, what, stim in cases():
        r = svcheck.check(os.path.join(SV, name + '.sv'), stim)
        verdict = 'same' if r['ok'] else ('AMBIGUOUS: ' if r['races'] else 'MISMATCH: ') + r['mismatch']
        print(f"{name:<9} {what:<22} {r['words']:>3} words  {r['cycles']:>7,} cycles  {r['changes']:>4} pin changes  {r['puts']:>3} host records  {verdict}")
        bad += not r['ok']
    sys.exit(1 if bad else 0)

if __name__ == '__main__': main()
