# SPDX-License-Identifier: Apache-2.0
"""A stand-in for the demo board's SDK object, with the names board/board.py uses and the GPIO numbers of the v3 board."""
import fakemachine as machine
from ttboard.mode import RPMode

class StandardPin:
    def __init__(self, name, gpio): self.name = name; self.gpio_num = gpio; self.raw_pin = machine.Pin(gpio); machine.ROLE[gpio] = name

class Port:
    def __init__(self, tt, name): self.tt = tt; self.name = name; self.v = 0
    def get(self):
        if self.name == 'uo_out': return machine.REC.answer('uo', [])
        return self.v
    def put(self, v):
        self.v = v
        if self.name == 'ui_in':
            for k in range(8): getattr(self.tt.pins, 'ui_in%d' % k).raw_pin.v = v >> k & 1
    value = property(get, put)

class Pins: pass
class Shuttle: pass
class Project:
    def __init__(self, tt): self.tt = tt
    def enable(self): self.tt.enabled = True

class DemoBoard:
    one = None
    @classmethod
    def get(cls):
        if cls.one is None: cls.one = cls()
        return cls.one
    def __init__(self):
        self.mode = RPMode.SAFE; self.enabled = False; self.hz = 0; self.in_reset = None; self.was_reset = False
        self.pins = Pins(); self.shuttle = Shuttle(); self.shuttle.tt_um_moirai = Project(self)
        for k in range(8):
            for name, base in (('ui_in', 17), ('uio', 25), ('uo_out', 33)):
                setattr(self.pins, '%s%d' % (name, k), StandardPin('%s%d' % (name, k), base + k))
        for name in ('ui_in', 'uo_out', 'uio_in', 'uio_out', 'uio_oe_pico'): setattr(self, name, Port(self, name))
    def clock_project_PWM(self, hz): self.hz = hz
    def reset_project(self, on):
        if self.in_reset and not on: self.was_reset = True
        self.in_reset = on
