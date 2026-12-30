# SPDX-License-Identifier: Apache-2.0
"""micropython test/replay_bringup.py [--board] [test/bring_up.json]      (from the top of the repository)

Runs board/moirai.py and board/bringup.py under MicroPython, the interpreter on the demo board.
There is no chip here: every transfer and every question to the board is answered from the record
that the simulation made (test/test.py, bring_up).  The two files must ask exactly what they asked
there, in the same order, and reach the same results.  So what is checked is that they mean the
same under MicroPython as under Python; the chip's side was checked where the record was made.

With --board, board/board.py is in the loop as well, on stand-ins for the machine module and the
board's SDK (test/fake_board): the same record, now reached through the pins and buses that file
sets up.  That checks its own logic (which pin is which, chip selects, what is driven when)
against the SDK as its source describes it.  It is not a run on a board."""
import sys, json
sys.path.insert(0, 'board')
import moirai, bringup

def plain(x):
    return list(x) if isinstance(x, (bytes, bytearray, list, tuple)) else x

class Record:
    def __init__(self, calls): self.calls = calls; self.n = 0; self.silent = None
    def skip(self):
        """With board.py in the loop, calls that only set pins leave no trace of their own: check the pins instead."""
        while self.silent and self.n < len(self.calls) and self.calls[self.n][0] in ('ui', 'uio', 'spi.close', 'i2c.close'):
            self.silent(self.calls[self.n][0], self.calls[self.n][1]); self.n += 1
    def answer(self, name, args):
        self.skip()
        if self.n >= len(self.calls): raise AssertionError('call %d: %s%r, but the record has ended' % (self.n, name, args))
        want, wargs, result = self.calls[self.n]; self.n += 1
        args = [plain(a) for a in args]
        if want != name or wargs != args:
            raise AssertionError('call %d: %s%r, but the record has %s%r' % (self.n - 1, name, args, want, wargs))
        return bytes(result) if isinstance(result, list) and name in ('xfer', 'spi.xfer', 'i2c.read') else result
    def fn(self, name): return lambda *a: self.answer(name, a)

class Bus:
    def __init__(self, rec, kind, names):
        for n in names: setattr(self, n, rec.fn(kind + '.' + n))

class Board:
    def __init__(self, rec):
        self.rec = rec
        for n in ('xfer', 'uo', 'ui', 'uio', 'pulse'): setattr(self, n, rec.fn(n))
    def spi(self, sck, mosi, miso, cs): return Bus(self.rec, 'spi', ('xfer', 'close'))
    def i2c(self, scl, sda): return Bus(self.rec, 'i2c', ('scan', 'write', 'read', 'close'))

args = [a for a in sys.argv[1:] if a != '--board']
with open(args[0] if args else 'test/bring_up.json') as f: doc = json.load(f)
rec = Record(doc['calls']); said = []
if '--board' in sys.argv:
    sys.path.insert(0, 'test/fake_board')
    import fakemachine, time
    if not hasattr(time, 'sleep_ms'):                       # Python: the three calls of MicroPython's time that board.py uses
        time.sleep_ms = lambda n: None; time.ticks_ms = lambda: 0; time.ticks_diff = lambda a, b: a - b
    sys.modules['machine'] = fakemachine; fakemachine.REC = rec
    import board
    from ttboard.demoboard import DemoBoard
    from ttboard.mode import RPMode
    b = board.Board(); tt = DemoBoard.get(); how = 'through board/board.py, '
    assert tt.mode == RPMode.ASIC_RP_CONTROL and tt.enabled and tt.hz == 60000000 and tt.was_reset and not tt.in_reset
    def state(name, args):
        """What board.py has done to the inputs and pads must be what the script asked for at this point."""
        if name == 'ui': assert [fakemachine.level('ui_in%d' % k) for k in range(5)] == [args[0] >> k & 1 for k in range(5)], 'inputs 8-12'
        if name == 'uio': assert (tt.uio_oe_pico.value, args[0]) == (0, None) or (tt.uio_oe_pico.value, tt.uio_in.value) == (0xFF, args[0]), 'pads'
    rec.silent = state
else:
    b = Board(rec); how = ''
out = bringup.run(moirai.Moirai(b.xfer), b, said.append)
for line in said: print(line)
rec.skip()
assert rec.n == len(rec.calls), 'the record has %d calls, %d were made' % (len(rec.calls), rec.n)
assert [list(x) for x in out] == doc['result'], 'not the results of the record'
print('%s %s, %sthe same %d calls and the same %d results as in the simulation' % (sys.implementation.name, '.'.join(str(x) for x in sys.implementation.version[:3]), how, rec.n, len(out)))
