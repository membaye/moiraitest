#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""svtest: every program in sv/, compiled and compared with Icarus Verilog (tools/svcheck.py).

    python3 tools/svtest.py
"""
import os, random, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import svcheck, mosv, devices, zoo
SV = os.path.join(HERE, '..', 'sv')
RTL = os.path.exists(os.path.join(HERE, '..', 'sim', 'obj', 'sys_tb'))      # sh sim/build.sh: then the RTL runs each program too

def uart_stream(data, bit, t0=700, gap=1500):
    """Pin changes of 8N1 frames, one clock cycle per unit."""
    ev = [(0, 1)]; t = t0
    for byte in data:
        for b in [0] + [byte >> i & 1 for i in range(8)] + [1]: ev.append((t, b)); t += bit
        t += gap
    return ev, t

class I2CTarget:
    """A memory at address 0x50 that holds the clock low for a while after every byte.  Called once a cycle with
    the bus as it was the cycle before; returns the levels it drives (1 = released)."""
    def __init__(s, read, hold=90, hang_after=None):
        s.scl = s.sda = 1; s.st = 'idle'; s.n = s.sh = 0; s.mem = []; s.rd = list(read); s.hold = 0; s.hold_len = hold
        s.addr = None; s.out = 0; s.drv = dict(scl=1, sda=1); s.bytes = 0; s.hang_after = hang_after
    def __call__(s, T, bus):
        scl, sda = bus['scl'], bus['sda']; p, q = s.scl, s.sda; s.scl, s.sda = scl, sda
        if s.hold:
            s.hold -= 1
            if not s.hold: s.drv['scl'] = 1
        if scl and p and sda != q:
            if sda: s.st = 'idle'; s.drv['sda'] = 1
            else: s.st = 'addr'; s.n = s.sh = 0
            return s.drv
        if s.st in ('idle', 'end'): return s.drv
        if scl and not p:
            if s.n < 8: s.sh = s.sh << 1 & 255 | sda
            elif s.st == 'read' and sda: s.st = 'end'
            s.n += 1
        if p and not scl:
            if s.n == 8:
                ok = False
                if s.st == 'addr': s.addr = s.sh; ok = s.sh >> 1 == 0x50
                elif s.st == 'write': s.mem.append(s.sh); ok = True
                s.drv['sda'] = 0 if ok else 1
                if s.st == 'addr' and not ok: s.st = 'end'
                s.bytes += 1; s.drv['scl'] = 0
                s.hold = 10 ** 9 if s.hang_after is not None and s.bytes > s.hang_after else s.hold_len
            elif s.n == 9:
                s.n = 0; s.drv['sda'] = 1
                if s.st == 'addr': s.st = 'read' if s.addr & 1 else 'write'
            if s.st == 'read' and s.n < 8:
                if s.n == 0: s.out = s.rd.pop(0) if s.rd else 0xff
                s.drv['sda'] = s.out >> (7 - s.n) & 1
        return s.drv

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
    yield 'ws2812', 'three LEDs, then a pause', dict(cycles=9000, host={'0': [0xff, 0x00, 0xa5, 0x12, 0x34, 0x56, 0x80, 0x01, 0x7e]})
    # reset, the read-ROM command, eight bytes back, reset again; then the same with nothing on the wire
    ROM = [0x28, 0xff, 0x4b, 0x46, 0x92, 0x16, 0x03, 0x5c]
    yield 'onewire', 'read a device\'s ROM', dict(cycles=425000, host={'0': [0, 1, 0x33] + [2] * 8 + [0]}), devices.OneWireDevice(ROM)
    yield 'onewire', 'nobody on the wire', dict(cycles=95000, host={'0': [0, 1, 0x33, 0]})
    # a write, a read, an address nobody answers, then a target that never lets go of the clock
    yield 'i2c', 'write, read, no answer', dict(cycles=52000, host={'0': [3, 0xa0, 0x12, 0xef, 3, 0xa1, 2, 0x42, 0x99, 2, 0xa0, 0x77]}), I2CTarget([0x3c, 0x81])
    # more programs that only send: the three-way comparison is the test here, the decoders of tools/devices.py are in test/test.py
    yield 'dshot', 'three throttle frames', dict(cycles=7000, host={'0': [0x41, 0x23, 0x00, 0x00, 0xff, 0xff]})
    yield 'dmx', 'a packet of five slots', dict(cycles=40000, host={'0': [5, 0, 10, 20, 255, 0x55]})
    yield 'lin', 'a frame of three bytes', dict(cycles=290000, host={'0': [0x23, 3, 0x11, 0x22, 0xf0]})
    yield 'i2s', 'four samples', dict(cycles=6000, host={'0': [0x12, 0x34, 0xab, 0xcd, 0x80, 0x01, 0x7f, 0xfe, 0, 0, 0, 0]})
    # the programs of tools/zoo.py that are new: the same stimulus as on the chip, where sigrok's decoders judge them
    for e in zoo.ZOO:
        if e['name'] in ('ir_nec', 'ir_rc5', 'wiegand', 'dali', 'mdio', 'servo', 'stepper', 'morse', 'cec', 'microwire', 'quadrature', 'em4100', 'dcf77',
                         'tdm', 'ir_rc6', 'dsi', 'rc_switch'):
            yield e['prog'][3:], e['title'][:22], dict(cycles=e['cycles'] + 500, host={'0': e['host'][:16]}, params=e.get('params'))
    yield 'i2c', 'the clock held low', dict(cycles=75000, host={'0': [3, 0xa0, 0x55, 0x66]}), I2CTarget([], hang_after=1)

# Programs the compiler has to refuse, and the phrase its refusal has to contain; each with a neighbour it has to take.
REFUSED = [
    # a branch starts in the instant of the instruction that starts it, even when that instruction then lets time
    # pass for the parent (the second branch's delay): found by svfuzz in CI on 28 December 2026
    ('a pin written, then written again at once by a branch of a fork',
     """module t ((* pin = 0 *) output logic o);
  import moirai::*;
  initial begin
    #5; o = 0;
    fork
      begin %s o = 1; #20; end
      begin #3; #8; end
    join
  end
endmodule
""", 'two levels in the same instant'),
]

def refusals():
    bad = 0
    for what, text, phrase in REFUSED:
        try: mosv.compile_sv(text % ''); got = 'compiled'
        except mosv.SvError as e: got = str(e)
        try: mosv.compile_sv(text % '#1;'); ok2 = True
        except mosv.SvError as e: ok2 = False
        ok = phrase in got and ok2
        print(f"refused   {what}: {'yes, and its neighbour with a delay is taken' if ok else 'NO: ' + (got if phrase not in got else 'the neighbour is refused too')}")
        bad += not ok
    return bad

def main():
    bad = refusals()
    for name, what, stim, *dev in cases():
        r = svcheck.check(os.path.join(SV, name + '.sv'), stim, device=dev[0] if dev else None, rtl=RTL)
        if dev and name == 'i2c' and not dev[0].hang_after and dev[0].mem != [0x12, 0xef, 0x77]:
            r['ok'] = False; r['mismatch'] = f'the target was written {dev[0].mem}'; r['races'] = 0
        if dev and name == 'onewire' and (dev[0].got != [0x33] or dev[0].resets != 2 or dev[0].out):
            r['ok'] = False; r['mismatch'] = f'the device saw commands {dev[0].got}, {dev[0].resets} resets'; r['races'] = 0
        verdict = 'same' if r['ok'] else ('AMBIGUOUS: ' if r['races'] else 'MISMATCH: ') + r['mismatch']
        if RTL and r['ok']: verdict += f"; RTL too (to cycle {r['rtl']['end']:,}, longest lag {r['rtl']['lag']}, estimated {r['lag']})"
        print(f"{name:<9} {what:<22} {r['words']:>3} words  {r['cycles']:>7,} cycles  {r['changes']:>4} pin changes  {r['puts']:>3} host records  {verdict}")
        bad += not r['ok']
    sys.exit(1 if bad else 0)

if __name__ == '__main__': main()
